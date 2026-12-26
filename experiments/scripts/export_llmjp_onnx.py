"""Merge a kana LLM-jp 3 150M or 440M LoRA into cached ONNX CPU graphs."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np
import onnx
from onnx import TensorProto as T, helper, numpy_helper
from safetensors.numpy import load_file


def merged(folder, adapter):
    import torch
    from safetensors import safe_open
    torch.set_num_threads(2)
    config = json.loads((folder / 'config.json').read_text('utf8'))
    large = config['hidden_size'] == 1024
    name = 'llm-jp/llm-jp-3-' + ('440m' if large else '150m')
    revision = ('0bfbf24efdcc5e4c57327e9c52e8cd832637adc2' if large else
                'b112feef602fff752e4dac4c30af6a2c2fa41c7a')
    if adapter is None:
        info = dict(model=name, revision=revision)
        lora = dict(target_modules=[])
    else:
        info = json.loads((adapter / 'metadata.json').read_text('utf8'))
        lora = json.loads((adapter / 'adapter_config.json').read_text('utf8'))
    expected = dict(model_type='llama', hidden_size=1024 if large else 512,
                    intermediate_size=3584 if large else 2048,
                    num_hidden_layers=16 if large else 12, num_attention_heads=8, num_key_value_heads=8,
                    vocab_size=99584, rope_theta=10000, rms_norm_eps=1e-5, rope_scaling=None,
                    hidden_act='silu', attention_bias=False, mlp_bias=False)
    if any(config.get(k) != v for k, v in expected.items()):
        raise ValueError('Unsupported base model configuration')
    if (folder / 'info.json').exists():
        source = json.loads((folder / 'info.json').read_text('utf8'))
        if source['sha'] != info['revision'] or source['id'] != info['model']:
            raise ValueError('Base and adapter revisions do not match')
    if adapter and (info['revision'] != revision or info['model'] != name
            or lora['base_model_name_or_path'] != name
            or lora['r'] != (32 if large and info['variant']=='440-blend' else 16)
            or lora['lora_alpha'] != 32 or lora['use_dora']
            or lora['use_rslora'] or lora['fan_in_fan_out']):
        raise ValueError('Expected a compatible kana adapter for LLM-jp')
    delta = load_file(adapter / 'adapter_model.safetensors') if adapter else {}
    weights = {}
    with safe_open(folder / 'model.safetensors', framework='pt') as f:
        for key in f.keys():
            w = f.get_tensor(key).float()
            if key.split('.')[-2] in lora['target_modules']:
                prefix = 'base_model.model.' + key[:-6]
                a, b = [torch.from_numpy(delta.pop(prefix + 'lora_' + side + '.weight')).float()
                        for side in 'AB']
                w.addmm_(b, a, alpha=lora['lora_alpha'] / lora['r'])
            weights[key] = w.numpy()
    if delta or adapter and len(lora['target_modules']) != 7:
        raise ValueError('Expected all seven projections per layer')
    return weights


def quant_rows(w):
    # One scale per output channel (or token for the embedding table).
    scale = np.maximum(np.max(np.abs(w), axis=1, keepdims=True) / 127, 1e-12)
    return np.rint(w / scale).clip(-127, 127).astype(np.int8), scale


def calibrate(folder, weights):
    """Collect input-channel maxima on short Japanese prompts outside the benchmarks."""
    import torch
    from transformers import LlamaConfig, LlamaForCausalLM
    from tokenizers import Tokenizer
    model = LlamaForCausalLM(LlamaConfig.from_json_file(str(folder / 'config.json'))).eval()
    model.load_state_dict({key: torch.from_numpy(w) for key, w in weights.items()})
    tokenizer = Tokenizer.from_file(str(folder / 'tokenizer.json'))
    peaks = {}

    def collect(key):
        def observe(_, inputs):
            maxima = inputs[0].abs().amax((0, 1)).numpy()
            peaks[key] = np.maximum(peaks.get(key, 0), maxima)
        return observe

    for key, module in model.named_modules():
        if isinstance(module, torch.nn.Linear):
            module.register_forward_pre_hook(collect(key))
    with torch.inference_mode():
        for text in [
            'こんにちは。明日の夕方には駅前の本屋さんに寄れると思っています。',
            '返信が遅れてすみません。お忙しいところ、丁寧に説明していただき感謝しております。',
            '開発中に不具合が出た。キャッシュを消すと直ったが原因が分からない。',
            '今年の夏はずいぶんと暑かったですね。昨日も冷たいアイスを買いました。',
            '12月15日、午前10時30分に出発。集合場所をどこにするか相談しよう。',
            'あれ？まだ何も表示されないのかな。少し待ってみようか。',
            '新製品の販売開始時期についてご意見をお聞かせ願えますでしょうか。',
        ]:
            model(torch.tensor([[1] + tokenizer.encode(text, add_special_tokens=False).ids]),
                  use_cache=False)
    return peaks


def export(weights, dest, precision, metadata, peaks=None):
    nodes, init, inputs, outputs = [], [], [], []
    def const(x):
        name = 'c' + str(len(init))
        init.append(numpy_helper.from_array(np.asarray(x), name))
        return name

    def node(kind, *args, count=1, **attrs):
        name = 'v' + str(len(nodes))
        names = [name + '_' + str(i) for i in range(count)]
        nodes.append(helper.make_node(kind, list(args), names, name=name, **attrs))
        return names[0] if count == 1 else names

    def linear(x, key):
        w = weights[key + '.weight']
        if precision == 'fp32':
            return node('MatMul', x, const(w.T))
        if precision == 'smooth':
            # Equal and opposite scaling preserves x @ W.T before rounding.
            factor = np.sqrt(np.maximum(peaks[key], 1e-5) / np.maximum(np.abs(w).max(0), 1e-5))
            x = node('Div', x, const(factor))
            w = w * factor
        if precision in ('w8', 'w4', 'w4a8'):
            from onnxruntime.capi import _pybind_state as ort
            bits = int(precision[1])
            n, k = w.shape
            block = 64
            packed = np.empty((n, k // block, block * bits // 8), np.uint8)
            scales = np.empty((n, k // block), np.float32)
            zeros = np.zeros((n, k // block), np.uint8)
            quantize = getattr(ort, f'quantize_matmul_{bits}bits')
            quantize(packed, np.ascontiguousarray(w.T), scales, zeros, block, n, k, True)
            return node('MatMulNBits', x, const(packed), const(scales), domain='com.microsoft',
                        K=k, N=n, bits=bits, block_size=block, accuracy_level=4 if precision=='w4a8' else 1)
        q, scale = quant_rows(w)
        u, sx, zx = node('DynamicQuantizeLinear', x, count=3)
        prod = node('MatMulInteger', u, const(q.T), zx, zero)
        return node('Mul', node('Cast', prod, to=T.FLOAT), node('Mul', sx, const(scale[:, 0])))

    def norm(x, key):
        mean = node('ReduceMean', node('Mul', x, x), axes=[-1], keepdims=1)
        return node('Mul', node('Div', x, node('Sqrt', node('Add', mean, eps))),
                    const(weights[key + '.weight']))

    def heads(x):
        return node('Transpose', node('Reshape', x, hshape), perm=[0, 2, 1, 3])

    def rotary(x):
        a, b = node('Split', x, axis=-1, count=2)
        rotated = node('Concat', node('Neg', b), a, axis=-1)
        return node('Add', node('Mul', x, cos), node('Mul', rotated, sin))

    for name in ('ids', 'positions'):
        inputs.append(helper.make_tensor_value_info(name, T.INT64, [1, 'length']))
    emb = weights['model.embed_tokens.weight']
    if precision != 'fp32':
        if precision in ('int8', 'smooth'):
            zero = const(np.int8(0))
        q, scale = quant_rows(emb)
        x = node('Mul', node('Cast', node('Gather', const(q), 'ids'), to=T.FLOAT),
                 node('Gather', const(scale), 'ids'))
    else:
        x = node('Gather', const(emb), 'ids')
    eps = const(np.float32(1e-5))
    width = emb.shape[1]
    dim = width // 8
    half = dim // 2
    hshape = const(np.array([1, -1, 8, dim], np.int64))
    flat = const(np.array([1, -1, width], np.int64))
    first, second, last = [const(np.int64(i)) for i in (0, 1, -1)]
    axes = const(np.array([0], np.int64))
    axis_last = const(np.array([-1], np.int64))
    temp = const(np.float32(dim ** -.5))
    angles = np.outer(np.arange(4096), 10000.0 ** (-np.arange(half) / half))
    angles = np.tile(angles, (1, 2)).astype(np.float32)
    cos, sin = [node('Gather', const(fn(angles)), 'positions') for fn in (np.cos, np.sin)]
    # Absolute positions are contiguous and start at the length of the KV cache.
    end = node('Add', node('Gather', node('Squeeze', 'positions', axes), last), second)
    indices = node('Range', first, end, second)
    future = node('Greater', indices, node('Unsqueeze', 'positions', axis_last))
    mask = node('Where', future, const(np.float32(-1e9)), const(np.float32(0)))
    for i in range({512: 12, 1024: 16}[width]):
        past = f'past{i}'
        inputs.append(helper.make_tensor_value_info(past, T.FLOAT, [2, 1, 8, 'past', dim]))
        layer = f'model.layers.{i}.'
        att = layer + 'self_attn.'
        z = norm(x, layer + 'input_layernorm')
        q, k, v = [heads(linear(z, att + part + '_proj')) for part in 'qkv']
        q, k = rotary(q), rotary(k)
        k, v = [node('Concat', node('Gather', past, idx), new, axis=2)
                for idx, new in ((first, k), (second, v))]
        present = node('Concat', node('Unsqueeze', k, axes), node('Unsqueeze', v, axes), axis=0)
        outputs.append(helper.make_tensor_value_info(present, T.FLOAT, [2, 1, 8, 'total', dim]))
        scores = node('MatMul', q, node('Transpose', k, perm=[0, 1, 3, 2]))
        attention = node('Softmax', node('Add', node('Mul', scores, temp), mask), axis=-1)
        y = node('Transpose', node('MatMul', attention, v), perm=[0, 2, 1, 3])
        x = node('Add', x, linear(node('Reshape', y, flat), att + 'o_proj'))
        z = norm(x, layer + 'post_attention_layernorm')
        mlp = layer + 'mlp.'
        gate = linear(z, mlp + 'gate_proj')
        y = node('Mul', node('Mul', gate, node('Sigmoid', gate)), linear(z, mlp + 'up_proj'))
        x = node('Add', x, linear(y, mlp + 'down_proj'))
    logits = linear(norm(node('Gather', x, last, axis=1), 'model.norm'), 'lm_head')
    outputs.insert(0, helper.make_tensor_value_info(logits, T.FLOAT, [1, 99584]))
    graph = helper.make_graph(nodes, 'kana-llmjp', inputs, outputs, init)
    opsets = [helper.make_opsetid('', 17)]
    if precision in ('w8', 'w4', 'w4a8'):
        opsets.append(helper.make_opsetid('com.microsoft', 1))
    model = helper.make_model(graph, opset_imports=opsets, ir_version=9)
    helper.set_model_props(model, metadata)
    onnx.checker.check_model(model)
    onnx.save(model, dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('adapter', type=Path, nargs='?', help='omit for base model')
    parser.add_argument('output', type=Path)
    parser.add_argument('--formats', nargs='+', choices=['fp32', 'int8', 'w8', 'w4', 'w4a8', 'smooth'],
                        default=['smooth', 'fp32'])
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    weights = merged(args.base, args.adapter)
    if args.adapter:
        meta = json.loads((args.adapter / 'metadata.json').read_text('utf8'))
    else:
        source = json.loads((args.base / 'info.json').read_text('utf8'))
        meta = dict(model=source['id'], revision=source['sha'], variant='base')
    def digest(path):
        with path.open('rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest()
    provenance = dict(base=meta['model'], revision=meta['revision'], variant=meta['variant'],
                      base_sha256=digest(args.base / 'model.safetensors'),
                      adapter_sha256=digest(args.adapter / 'adapter_model.safetensors') if args.adapter else '')
    peaks = calibrate(args.base, weights) if 'smooth' in args.formats else None
    for precision in args.formats:
        path = args.output / (precision + '.onnx')
        export(weights, path, precision, dict(provenance, precision=precision), peaks)
        print(path, path.stat().st_size, flush=True)
    shutil.copyfile(args.base / 'config.json', args.output / 'config.json')
    shutil.copyfile(args.base / 'tokenizer.json', args.output / 'tokenizer.json')
