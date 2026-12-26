"""Convert nazunaex/MiniCPM5-2B-ja-cpt-v1 (35cae0c) to llama.cpp BF16."""
import json
from pathlib import Path
import struct

import gguf
import numpy as np


def pack(root, dest):
    cfg = json.loads((root / 'config.json').read_bytes())
    tok = json.loads((root / 'tokenizer.json').read_bytes())
    weights = root / 'model.safetensors'
    with weights.open('rb') as f:
        header = json.loads(f.read(struct.unpack('<Q', f.read(8))[0]))
        start = f.tell()
    header.pop('__metadata__', None)
    if weights.stat().st_size != start + max(v['data_offsets'][1] for v in header.values()):
        raise ValueError('Incomplete model.safetensors')
    w = gguf.GGUFWriter(dest, 'llama')
    w.add_name(root.name)
    w.add_block_count(cfg['num_hidden_layers'])
    w.add_context_length(cfg['max_position_embeddings'])
    w.add_embedding_length(cfg['hidden_size'])
    w.add_feed_forward_length(cfg['intermediate_size'])
    w.add_head_count(cfg['num_attention_heads'])
    w.add_head_count_kv(cfg['num_key_value_heads'])
    w.add_rope_freq_base(cfg['rope_parameters']['rope_theta'])
    w.add_layer_norm_rms_eps(cfg['rms_norm_eps'])
    w.add_file_type(gguf.LlamaFileType.MOSTLY_BF16)
    w.add_tokenizer_model('gpt2')
    w.add_tokenizer_pre('llama-bpe')
    vocab = [f'[PAD{i}]' for i in range(cfg['vocab_size'])]
    types = [gguf.TokenType.UNUSED] * len(vocab)
    for s, i in tok['model']['vocab'].items():
        vocab[i], types[i] = s, gguf.TokenType.NORMAL
    for t in tok['added_tokens']:
        vocab[t['id']] = t['content']
        types[t['id']] = gguf.TokenType.CONTROL if t['special'] else gguf.TokenType.USER_DEFINED
    w.add_token_list(vocab)
    w.add_token_types(types)
    w.add_token_merges([' '.join(pair) for pair in tok['model']['merges']])
    w.add_bos_token_id(0)
    w.add_eos_token_id(1)
    w.add_add_bos_token(True)
    names = gguf.get_tensor_name_map(gguf.MODEL_ARCH.LLAMA, cfg['num_hidden_layers'])
    for key, info in header.items():
        assert info['dtype'] == 'BF16'
        name = names.get_name(key, try_suffixes=('.weight',))
        assert name, key
        a = np.memmap(weights, dtype='<u2', mode='r', shape=tuple(info['shape']),
                      offset=start + info['data_offsets'][0])
        if a.ndim == 1:
            w.add_tensor(name, (a.astype('<u4') << 16).view('<f4'))
            continue
        # HF uses split halves for rotary pairs. llama.cpp expects adjacent rows.
        if key.endswith(('q_proj.weight', 'k_proj.weight')):
            a = a.reshape(-1, 2, 64, a.shape[1]).swapaxes(1, 2).reshape(a.shape)
        w.add_tensor(name, a.view(np.uint8), raw_dtype=gguf.GGMLQuantizationType.BF16)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()


if __name__ == '__main__':
    pack(Path('models/minicpm5-ja'), Path('build/minicpm5-ja-bf16.gguf'))
