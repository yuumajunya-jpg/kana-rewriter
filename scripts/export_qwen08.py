"""Pack and export an isolated Qwen3.5-0.8B CPU candidate."""
import argparse
from dataclasses import replace
from hashlib import file_digest
from pathlib import Path
from scripts.qwen_ort_pack import pack, cfg
from scripts.qwen_embedding import extract
from scripts.qwen_ort_export import export

ROOT = Path('build/q08')
BASE_SHA256 = '99fe51dc14029f8fb69c9c90a8c59ce733488df22a2de09f4e69203bf1e9fd93'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pack', action='store_true')
    parser.add_argument('--baseline', action='store_true')
    parser.add_argument('--adapter', type=Path)
    parser.add_argument('--filename', default='model.onnx')
    args = parser.parse_args()
    base = ROOT / 'base.gguf'
    with base.open('rb') as f:
        if file_digest(f, 'sha256').hexdigest() != BASE_SHA256:
            raise ValueError('Unexpected Qwen 0.8B GGUF')
    settings = replace(cfg, completion_model_path=str(base), completion_lora_path='')
    if args.pack:
        extract(base, ROOT / 'embedding.q6')
        pack(settings, ROOT)
    if args.adapter:
        if Path(args.filename).name != args.filename or not args.filename.endswith('.onnx'):
            parser.error('expected a .onnx filename in build/q08')
        export(settings, ROOT, args.adapter, filename=args.filename)
    if args.baseline:
        export(settings, ROOT, filename='baseline.onnx')


if __name__ == '__main__':
    main()
