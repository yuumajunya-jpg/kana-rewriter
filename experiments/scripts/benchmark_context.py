"""Compare rolling vs bounded, anchored left context in a sequential typing replay."""
import argparse
import json
from pathlib import Path
import random

import numpy as np

from scripts.benchmark_llmjp_kv import PrefixCache, Predictor, predict, percentile
from scripts.benchmark_completion import repeat_flag


def window_start(start, end, low, high):
    """Retain the beginning until the cap, then keep the most recent low characters."""
    if start is None or end < start or end - start > high:
        return max(0, end - low)
    return start


def replay(model, text, low, high, cached):
    cache = PrefixCache() if cached else None
    start = None
    rows = []
    for end in range(len(text)-40, len(text), 2):
        new = window_start(start, end, low, high)
        prompt = text[new:end]
        ref = text[end:]
        parts, decision, finish = predict(model, prompt, cache)
        best = max(len(s) for n in [0,1,2,3,4,len(parts)]
                   if ref.startswith(s := ''.join(parts[:n])))
        rows.append(dict(length=len(prompt), first=decision, total=finish, best=best,
                         shown=bool(parts), repeats=repeat_flag(prompt, ''.join(parts), ref),
                         reused=bool(cache and cache.reused), reset=start!=new, parts=parts))
        start = new
    return rows


def report(groups):
    rows = [r for group in groups for r in group]
    return dict(n=len(rows), first=percentile([r['first'] for r in rows]),
                total=percentile([r['total'] for r in rows]),
                length=round(np.mean([r['length'] for r in rows]),1),
                hits=sum(r['best']>0 for r in rows),
                **{k:sum(r[k] for r in rows) for k in ['best','shown','repeats','reused','reset']})


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('model', type=Path)
    p.add_argument('--texts', type=Path, default=Path('tests/completion_context.txt'))
    p.add_argument('--report', type=Path, default=Path('build/context.json'))
    p.add_argument('--compact', action='store_true', help='Compare shorter anchors with 32 and 32–64')
    args = p.parse_args()
    texts = [s for s in args.texts.read_text('utf-8-sig').splitlines() if s and not s.startswith('[')]
    assert all(len(s)>=168 for s in texts)
    model = Predictor(args.model, 2)
    for s in texts[:4]:
        predict(model, s[:64], None)
    modes = [(n,n,False) for n in [32,64,128]]
    modes += [(n,n+32,c) for n in [32,64,96] for c in (False,True)]
    if args.compact:
        modes = [(32,32,False)] + [(lo,hi,c) for lo,hi in [(16,32),(24,32),(32,64)]
                                   for c in (False,True)]
    results = {m:[] for m in modes}
    rng = random.Random(171)
    for i, text in enumerate(texts):
        for m in rng.sample(modes,len(modes)):
            results[m].append(replay(model,text,*m))
        print('Passage',i+1,flush=True)
    summaries = {}
    for m,groups in results.items():
        low,high,cache = m
        summary = report(groups)
        if cache:
            summary['changed'] = sum(a['parts']!=b['parts'] for group,baseline in
                zip(groups,results[low,high,False]) for a,b in zip(group,baseline))
        gains = [sum(r['best'] for r in group)-sum(r['best'] for r in baseline)
                 for group,baseline in zip(groups,results[32,32,False])]
        samples=np.random.default_rng(171).choice(gains,(5000,len(gains))).sum(1)
        summary['gain_interval']=np.percentile(samples,[2.5,97.5]).tolist()
        summaries[str(m)] = summary
        print(m,summary)
    args.report.write_text(json.dumps(summaries,indent=2),encoding='utf8')
