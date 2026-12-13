"""Prepare the two exported INT8 graphs and rinna tokenizer for Windows packaging."""
import argparse
import json
import shutil
from pathlib import Path

from transformers import AutoTokenizer


def prepare(source, graphs, output):
    config = json.loads((source / 'config.json').read_text(encoding='utf-8'))
    tokenizer = AutoTokenizer.from_pretrained(source, local_files_only=True, use_fast=False)
    tokenizer.do_lower_case = True
    keys = ('n_positions', 'n_head', 'n_embd', 'n_layer', 'bos_token_id', 'eos_token_id')
    if tokenizer.backend_tokenizer.get_vocab_size() != 32000:
        raise ValueError('Unexpected rinna vocabulary')
    data = dict(config={key: config[key] for key in keys}, special_ids=tokenizer.all_special_ids,
                tokenizer=tokenizer.backend_tokenizer.to_str())
    output.mkdir(parents=True, exist_ok=True)
    (output / 'rinna-tokenizer.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    shutil.copyfile(graphs / 'zenz_eval_pc.onnx', output / 'zenz.onnx')
    shutil.copyfile(graphs / 'rinna_eval_int.onnx', output / 'rinna.onnx')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--graphs', type=Path, default=Path('build'))
    parser.add_argument('--output', type=Path, default=Path('models/onnx'))
    args = parser.parse_args()
    prepare(args.source, args.graphs, args.output)
