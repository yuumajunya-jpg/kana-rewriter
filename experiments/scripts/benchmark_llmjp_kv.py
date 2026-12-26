"""Replay consecutive Japanese edits, comparing a single KV entry with full prefill."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from scripts.benchmark_llmjp_onnx import Predictor, percentile, blocks, cases


class PrefixCache:
    """Single stream, single model. Never include generated predictions in the prompt KV."""
    def __init__(self):
        self.ids = ()
        self.layers = ()
        self.reused = 0

    def lookup(self, ids, empty):
        n = 0
        for a, b in zip(self.ids, ids[:-1]):
            if a != b:
                break
            n += 1
        # The last input token is needed to recompute logits. BOS alone isn't useful.
        self.reused = n if n > 1 else 0
        if not self.reused:
            return 0, empty
        if n == len(self.ids):
            return n, self.layers
        return n, [np.ascontiguousarray(x[:, :, :, :n, :]) for x in self.layers]

    def store(self, ids, layers):
        self.ids, self.layers = tuple(ids), layers


def predict(model, prompt, cache):
    start = perf_counter()
    stream = blocks(model.steps(prompt, prefix_cache=cache))
    head = next(stream, '')
    decision = perf_counter()
    parts = [head, *stream] if head else []
    return parts, (decision-start)*1000, (perf_counter()-start)*1000


def evaluate(model, rows, mode):
    records = []
    for i, (text, ref) in enumerate(rows):
        lead = rows[i-1][0] + rows[i-1][1]
        cache = PrefixCache()
        prev = None
        for cut in [4, 2, 0]:
            active = text[:len(text)-cut]
            target = text[len(active):] + ref
            if mode == 'rolling':
                prompt = (lead + active)[-32:]
            elif mode == 'long':
                prompt = lead[-32:] + active
            else:
                prompt = active
            if prev is None:
                prev = predict(model, prompt, cache)[0]
                continue
            if len(records) % 2:
                full = predict(model, prompt, None)
                cached = predict(model, prompt, cache)
            else:
                cached = predict(model, prompt, cache)
                full = predict(model, prompt, None)
            def best(parts):
                return max(len(s) for n in (0, 1, 2, 3, 4, len(parts))
                           if target.startswith(s := ''.join(parts[:n])))
            old = ''.join(prev)
            suffix = old[2:] if old.startswith(active[-2:]) else ''
            records.append(dict(reused=cache.reused, tokens=len(cache.ids),
                                full=full[1:], cached=cached[1:],
                                changed=full[0]!=cached[0], shown=[bool(full[0]), bool(cached[0])],
                                first_changed=full[0][:1]!=cached[0][:1],
                                chars=[best(full[0]), best(cached[0])],
                                suffix=bool(suffix),
                                stale=bool(suffix) and not ''.join(full[0]).startswith(suffix)))
            prev = full[0]
    summary = dict(mode=mode, cases=len(records))
    for name in ('full', 'cached'):
        for j, stage in enumerate(('decision', 'end')):
            summary[name+'_'+stage] = percentile([r[name][j] for r in records])
    for key in ('shown', 'chars'):
        summary[key] = np.sum([r[key] for r in records], axis=0).tolist()
    for key in ('changed', 'first_changed', 'suffix', 'stale'):
        summary[key] = sum(r[key] for r in records)
    summary['hits'] = sum(r['reused'] > 0 for r in records)
    summary['median_tokens'] = np.median([r['tokens'] for r in records])
    summary['median_reused'] = np.median([r['reused'] for r in records])
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('graph', type=Path)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--report', type=Path, default=Path('build/kv.json'))
    args = parser.parse_args()
    model = Predictor(args.graph, args.threads)
    rows = [(text, ref) for _, text, ref in cases([Path('tests/completion_transfer.txt'),
            Path('tests/completion_blind.txt')], ()) if len(text)>4]
    for prompt, _ in rows[:5]:
        predict(model, prompt, None)
    results = []
    for mode in ['short', 'long', 'rolling']:
        result = evaluate(model, rows, mode)
        print(result, flush=True)
        results.append(result)
        args.report.write_text(json.dumps(results, indent=2), encoding='utf8')
