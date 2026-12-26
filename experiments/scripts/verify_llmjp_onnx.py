"""Check cached ONNX scores against independent PyTorch LoRA inference."""
import argparse
import json
from pathlib import Path
import numpy as np
import onnxruntime as ort
import torch
from safetensors.torch import load_file
from transformers import LlamaForCausalLM, LlamaConfig
from tokenizers import Tokenizer


@torch.inference_mode()
def verify(base, adapter, graph, formats=('fp32', 'int8')):
    torch.set_num_threads(2)
    config = LlamaConfig.from_json_file(str(base / 'config.json'))
    config._attn_implementation = 'eager'
    model = LlamaForCausalLM(config).eval()
    model.load_state_dict(load_file(base / 'model.safetensors'))
    delta = load_file(adapter / 'adapter_model.safetensors')
    lora = json.loads((adapter / 'adapter_config.json').read_text('utf8'))
    scale = lora['lora_alpha'] / lora['r']

    def hook(a, b):
        def apply(module, inputs, output):
            return output + scale * ((inputs[0] @ a.T) @ b.T)
        return apply

    count = 0
    for name, mod in model.named_modules():
        prefix = 'base_model.model.' + name
        if prefix + '.lora_A.weight' in delta:
            mod.register_forward_hook(hook(delta[prefix + '.lora_A.weight'].float(),
                                           delta[prefix + '.lora_B.weight'].float()))
            count += 1
    assert count == 7 * config.num_hidden_layers
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    tok = Tokenizer.from_file(str(base / 'tokenizer.json'))
    prompts = ['雨', '本日はご参加いただき、誠にありがとうござい',
               '一時ファイルを削除してからもう一度試してみてください。' * 3]
    samples = []
    for prompt in prompts:
        ids = [1] + tok.encode(prompt, add_special_tokens=False).ids
        samples.append((ids, model(torch.tensor([ids])).logits[0, -1].numpy()))
    for precision in formats:
        session = ort.InferenceSession(str(graph / (precision + '.onnx')), opts,
                                       providers=['CPUExecutionProvider'])
        errors = []
        for ids, expected in samples:
            for cuts in ([len(ids)], [1, len(ids)-1, len(ids)]):
                shape = (2, 1, config.num_key_value_heads, 0,
                         config.hidden_size // config.num_attention_heads)
                cache = [np.empty(shape, np.float32)] * config.num_hidden_layers
                start = 0
                for end in cuts:
                    if end <= start:
                        continue
                    feed = {f'past{i}': a for i, a in enumerate(cache)}
                    feed.update(ids=np.array([ids[start:end]], np.int64),
                                positions=np.arange(start, end, dtype=np.int64)[None])
                    scores, *cache = session.run(None, feed)
                    start = end
                assert np.isfinite(scores).all()
                errors.append(np.max(np.abs(scores[0] - expected)))
                if precision == 'fp32':
                    np.testing.assert_allclose(scores[0], expected, atol=.002, rtol=.0001)
        print(adapter, precision, 'max absolute logit error', max(errors), flush=True)
        del session


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('base', 'adapter', 'graph'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('--formats', nargs='+', default=['fp32','int8'])
    args = parser.parse_args()
    verify(args.base, args.adapter, args.graph, args.formats)
