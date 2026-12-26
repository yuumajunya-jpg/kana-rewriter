"""Side-by-side comparison of 192 general completions, without synthetic slot tests."""
from pathlib import Path
import json
from scripts.lfm3_report import score


def read(model):
    rows = []
    for split, file in [('fresh','quality-fresh'),('adjacent','mini-held'),('test','lfm3-test')]:
        ref = json.loads(Path(f'build/{file}.json').read_bytes())
        if model=='mini-scale' and split=='fresh':
            split='quality'
        data = Path(f'build/pause-{model}-{split}.jsonl').read_bytes().splitlines()
        part = [json.loads(s) for s in data[:len(ref)]]
        assert [[r['prompt'],r['ref']] for r in part]==ref
        rows.extend(part)
    assert len(rows)==192
    return rows


if __name__ == '__main__':
    for name in ('mini-scale','mini-attn'):
        rows = read(name)
        print(name,score(rows))
        for group in (rows[:96],rows[96:144],rows[144:]):
            print(score(group)['by2s'])
        for mark in ('。','、'):
            print(mark, score([r for r in rows if r['prompt'].endswith(mark)]))
