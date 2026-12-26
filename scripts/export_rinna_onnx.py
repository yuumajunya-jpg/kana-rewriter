"""Export local rinna (xSmall/Small) or zenz xSmall GPT-2 weights for ONNX Runtime CPU."""
import argparse
import json
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto as T, helper, numpy_helper
from onnxruntime.quantization import QuantType, quantize_dynamic
from safetensors import safe_open


def export(folder, destination, *, zenz=False):
    config = json.loads((folder / 'config.json').read_text(encoding='utf-8'))
    expected = dict(model_type='gpt2', n_layer=6, n_embd=512, n_head=8,
                    vocab_size=32000, activation_function='gelu_new')
    if zenz:
        expected.update(vocab_size=6000, n_positions=1024)
    elif config.get('n_layer') == 12:
        expected.update(n_layer=12, n_embd=768, n_head=12)
    if any(config.get(k) != v for k, v in expected.items()):
        raise ValueError('Unexpected GPT-2 configuration')
    checkpoint = safe_open(folder / 'model.safetensors', framework='numpy')
    nodes, weights, inputs, outputs = [], [], [], []

    def tensor(name, array):
        weights.append(numpy_helper.from_array(array, name))
        return name

    def weight(key):
        return tensor(key, checkpoint.get_tensor('transformer.' + key).astype(np.float32, copy=False))

    def op(kind, *args, **kwargs):
        name = f'v{len(nodes)}'
        nodes.append(helper.make_node(kind, list(args), [name], name=name, **kwargs))
        return name

    def norm(x, key):
        return op('LayerNormalization', x, weight(key + '.weight'), weight(key + '.bias'),
                  epsilon=config['layer_norm_epsilon'])

    def linear(x, key):
        return op('Add', op('MatMul', x, weight(key + '.weight')), weight(key + '.bias'))

    for name in ('ids', 'positions'):
        inputs.append(helper.make_tensor_value_info(name, T.INT64, [1, 'length']))
    x = op('Add', op('Gather', weight('wte.weight'), 'ids'),
           op('Gather', weight('wpe.weight'), 'positions'))
    for i in range(config['n_layer']):
        key = f'h.{i}.'
        past, present, attention = f'past{i}', f'present{i}', f'att{i}'
        inputs.append(helper.make_tensor_value_info(past, T.FLOAT, [2, 1, config["n_head"], 'past', 64]))
        outputs.append(helper.make_tensor_value_info(present, T.FLOAT, [2, 1, config["n_head"], 'total', 64]))
        args = [norm(x, key + 'ln_1'), weight(key + 'attn.c_attn.weight'),
                weight(key + 'attn.c_attn.bias'), '', past]
        nodes.append(helper.make_node('Attention', args, [attention, present], name=attention,
                                      domain='com.microsoft', num_heads=config["n_head"], unidirectional=1))
        x = op('Add', x, linear(attention, key + 'attn.c_proj'))
        y = linear(norm(x, key + 'ln_2'), key + 'mlp.c_fc')
        y = op('FastGelu', y, domain='com.microsoft')
        x = op('Add', x, linear(y, key + 'mlp.c_proj'))

    # Only project the last position onto the vocabulary.
    last = tensor('last', np.array(-1, dtype=np.int64))
    x = op('Gather', norm(x, 'ln_f'), last, axis=1)
    out = op('MatMul', x, tensor('head', checkpoint.get_tensor('transformer.wte.weight').T.astype(np.float32)))
    outputs.insert(0, helper.make_tensor_value_info(out, T.FLOAT, [1, config['vocab_size']]))
    graph = helper.make_graph(nodes, 'zenz' if zenz else 'rinna', inputs, outputs, weights)
    opsets = [helper.make_opsetid('', 17), helper.make_opsetid('com.microsoft', 1)]
    model = helper.make_model(graph, opset_imports=opsets, ir_version=9)
    if zenz:
        from tokenizers import ByteLevelBPETokenizer
        tokenizer = ByteLevelBPETokenizer(str(folder / 'vocab.json'), str(folder / 'merges.txt'))
        tokenizer.add_special_tokens(['[UNK]', '[PAD]', '<s>', '</s>'])
        if tokenizer.token_to_id('</s>') != 3:
            raise ValueError('Unexpected zenz vocabulary')
        helper.set_model_props(model, {'zenz.tokenizer': tokenizer.to_str(),
                                       'source': 'Miwa-Keita/zenz-v3.2-xsmall',
                                       'license': 'CC-BY-SA-4.0'})
    onnx.checker.check_model(model)
    onnx.save(model, destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--zenz', action='store_true', help='Export zenz v3.2 xSmall from safetensors')
    parser.add_argument('--output', type=Path, default=Path('build'))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    prefix = 'zenz' if args.zenz else 'rinna'
    fp = args.output / f'{prefix}_eval_fp.onnx'
    export(args.folder, fp, zenz=args.zenz)
    name = 'zenz_eval_pc.onnx' if args.zenz else 'rinna_eval_int.onnx'
    quantize_dynamic(fp, args.output / name, weight_type=QuantType.QInt8, per_channel=args.zenz,
                     op_types_to_quantize=['MatMul', 'Attention'],
                     extra_options={'DefaultTensorType': T.FLOAT})
