"""Summarize raw prefix overlap and timing separately."""
import json
from pathlib import Path
from statistics import median
from os.path import commonprefix
import numpy as np


def load(name):
    return json.loads(Path('build/infer-'+name+'.json').read_bytes())


def paired(a,b):
    diff = np.array(a)-np.array(b)
    interval = np.percentile(np.random.default_rng(513).choice(diff,(10000,len(diff))).sum(1),[2.5,97.5])
    return int((diff>0).sum()),int((diff<0).sum()),interval


if __name__=='__main__':
    cases = load('cases')
    scores = {}
    for n in (32,128,512):
        for w in (1,3):
            answers = load(f'{n}-{w}')
            assert len(answers)==len(cases) and all(len(a)==w for a in answers)
            for k in sorted({1,w}):
                v = [max(len(commonprefix([s,ref])) for s in a[:k]) for a,(_,ref) in zip(answers,cases)]
                scores[n,w,k]=v
                print(n,w,k,sum(v),[sum(v[i:i+64]) for i in (0,64,128)],sum(x>=6 for x in v))
        print('beam vs greedy',paired(scores[n,3,1],scores[n,1,1]))
    for a,b in ((128,32),(512,128),(512,32)):
        print(a,'vs',b,paired(scores[a,1,1],scores[b,1,1]))
    rows = [json.loads(s) for s in Path('build/infer-cpu.jsonl').read_bytes().splitlines()]
    for n,w in [(32,1),(128,1),(512,1),(128,3)]:
        group = [r for r in rows if (r['n'],r['w'])==(n,w)]
        if group:
            print(n,w,len(group),*[median(r[k] for r in group) for k in ('pre','ms','steps')])
