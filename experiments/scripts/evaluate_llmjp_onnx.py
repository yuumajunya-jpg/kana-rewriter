"""Compare merged and quantized ONNX completions on the frozen Colab Tatoeba split."""
import argparse
import bz2
import hashlib
import json
from pathlib import Path
import random
import re
import unicodedata

import sentencepiece as sp

from scripts.benchmark_llmjp_onnx import Predictor, blocks, repeat_flag


def corpus_rows(root, *, partition='standard'):
    raw = (root / 'real-ja/ja.bz2').read_bytes()
    if hashlib.sha256(raw).hexdigest() != 'a8c1d6bf8d68bc566c4f563ac68dd8946ccbd8ddc2a76d84ba37243518582b37':
        raise ValueError('Need the same Tatoeba snapshot as the training run')
    tok = sp.SentencePieceProcessor(model_file=str(root / 'completion-eval/japanese-gpt2-small/spiece.model'))
    unique = {}
    for row in bz2.decompress(raw).decode().splitlines():
        s = row.split('\t')[-1].strip()
        if 12 <= len(s) <= 55 and s[-1] in '。！？' and re.search('[ぁ-ん]', s) and not re.search(r'[\s@<>]', s):
            unique.setdefault(re.sub(r'[0-9。、?!]+', '', unicodedata.normalize('NFKC', s)), s)
    texts = list(unique.values())
    rng = random.Random(177)
    rng.shuffle(texts)

    def split(start, count):
        rows = []
        for s in texts[start:]:
            d = rng.sample(range(2, min(len(s) - 4, 13)), 1)[0]
            a, b = s[:-d], s[-d:]
            x, z = tok.encode(a.lower()), tok.encode(b.lower())
            if z[:1] == [9]:
                z = z[1:]
            if z and len(x)+len(z) <= 38 and tok.decode(x) == a and tok.decode(x+z) == s:
                rows.append((a, b))
                if len(rows) == count:
                    return rows
        raise ValueError('Insufficient rows')

    # Mirror the notebook's RNG consumption, including its extension training split.
    used = set()
    for start, count in [(0, 512), (2000, 1024), (5000, 65536), (100000, 57344)]:
        group = split(start, count)
        if partition == 'replay' and start == 5000:
            return group[:4096]
        if partition == 'fresh':
            used.update(a+b for a,b in group)
    standard = split(180000, 2304)
    if partition == 'fresh':
        used.update(a+b for a,b in standard)
        return [(a,b) for a,b in split(185000, 3072) if a+b not in used][:2048]
    if partition != 'standard':
        raise ValueError(partition)
    rows = standard[:2048]
    lengths = [sum(lo <= len(b) <= hi for _, b in rows) for lo, hi in [(2, 4), (5, 8), (9, 12)]]
    if lengths != [651, 862, 535]:
        raise ValueError(f'Unexpected split: {lengths}')
    return rows


def score(model, prompt, ref):
    parts = list(blocks(model.steps(prompt)))
    text = ''.join(parts)
    choices = [''.join(parts[:n]) for n in (0, 1, 2, 3, 4, len(parts))]
    best = max(len(c) for c in choices if ref.startswith(c))
    return text, best, repeat_flag(prompt, text, ref), best == len(ref)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('graphs', nargs='+', type=Path)
    parser.add_argument('--root', type=Path, default=Path('models'))
    parser.add_argument('--report', type=Path, default=Path('build/llmjp-quality.json'))
    args = parser.parse_args()
    rows = corpus_rows(args.root)
    print('Evaluation rows:', len(rows), flush=True)
    results = []
    reference = {}
    for graph in args.graphs:
        model = Predictor(graph, 2)
        scores = [score(model, *row) for row in rows]
        del model
        record = dict(model=str(graph), cases=len(rows), shown=sum(bool(s[0]) for s in scores),
                      hits=sum(bool(s[1]) for s in scores), selectable=sum(s[1] for s in scores),
                      repeats=sum(s[2] for s in scores), full=sum(s[3] for s in scores))
        if graph.stem == 'fp32':
            reference[graph.parent] = scores
        elif graph.parent in reference:
            pairs = list(zip(reference[graph.parent], scores))
            record.update(identical=sum(a[0] == b[0] for a,b in pairs),
                          better=sum(a[1] < b[1] for a,b in pairs),
                          worse=sum(a[1] > b[1] for a,b in pairs))
        print(record, flush=True)
        results.append(record)
        args.report.write_text(json.dumps(results, indent=2), encoding='utf8')
