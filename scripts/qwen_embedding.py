"""Extract the original Q6_K embedding rows without bundling llama.cpp."""
from pathlib import Path
import gguf


def extract(source, dest):
    t = next(t for t in gguf.GGUFReader(source).tensors if t.name == 'token_embd.weight')
    if t.tensor_type.name != 'Q6_K' or t.data.shape not in ((248320, 1680), (248320, 840)):
        raise ValueError("Expected Qwen3.5 2B or 0.8B Q6_K input embeddings")
    t.data.tofile(dest)


if __name__ == '__main__':
    extract('models/qwen35-base.gguf', Path('build/qwen-ort/embedding.q6'))
