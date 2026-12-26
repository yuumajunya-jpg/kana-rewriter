"""Convert MLP adapters and optional MiniCPM5 attention adapters to llama.cpp."""
import argparse
from pathlib import Path
import gguf
import numpy as np


def export(source, dest, *, rank=8, arch="lfm2"):
    layers = {'lfm2':16, 'lfm3':24, 'qwen35':24, 'llama':42}[arch]
    writer = gguf.GGUFWriter(dest, arch)
    writer.add_type(gguf.GGUFType.ADAPTER)
    writer.add_string(gguf.Keys.Adapter.TYPE, 'lora')
    writer.add_float32(gguf.Keys.Adapter.LORA_ALPHA, 2.0*rank)
    with np.load(source, allow_pickle=False) as data:
        targets = ['ffn_up', 'ffn_gate', 'ffn_down']
        if arch == 'llama' and any('.attn_' in k for k in data.files):
            targets.extend(['attn_q','attn_k','attn_v','attn_output'])
        for layer in range(layers):
            for proj in targets:
                name = f'blk.{layer}.{proj}.weight'
                a, b = data[name+'.lora_a'], data[name+'.lora_b']
                if (a.shape[0] != rank or b.shape[1] != rank or a.dtype != np.float16 or
                        b.dtype != np.float16 or not np.isfinite(a).all() or not np.isfinite(b).all()):
                    raise ValueError(name)
                if proj in ('attn_q', 'attn_k'):
                    # Match the RoPE row order used by pack_minicpm5_ja.
                    b = b.reshape(-1, 2, 64, rank).swapaxes(1, 2).reshape(b.shape)
                writer.add_tensor(name+'.lora_a', np.ascontiguousarray(a))
                writer.add_tensor(name+'.lora_b', np.ascontiguousarray(b))
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('dest', type=Path)
    parser.add_argument('--arch', choices=['lfm2','lfm3','qwen35','llama'], default='lfm2')
    parser.add_argument('--rank', type=int, default=8)
    args = parser.parse_args()
    export(args.source, args.dest, arch=args.arch, rank=args.rank)

