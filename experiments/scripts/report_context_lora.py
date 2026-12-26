"""Compare matched input positions, resampling whole passages for KV."""
import json
import numpy as np

from scripts.train_context_lora import ROOT


def interval(delta, seed=391):
    rng = np.random.default_rng(seed)
    samples = rng.choice(delta,(5000,len(delta))).sum(1)
    return np.percentile(samples,[2.5,97.5]).round().astype(int).tolist()


def report():
    ref = json.loads((ROOT/'A.json').read_text('utf8'))
    for m in 'BCDE':
        rows = json.loads((ROOT/(m+'.json')).read_text('utf8'))
        for name in ('short','long','kv','reuse'):
            key = 'starts' if name=='reuse' else 'best'
            diff = np.array([int(a[key])-int(b[key]) for a,b in zip(rows[name],ref[name],strict=True)])
            if name=='kv':
                diff = diff.reshape(-1,20).sum(1)
            elif name=='reuse':
                diff = diff.reshape(-1,3).sum(1)
            print(m,name,diff.sum(),interval(diff))
        if (ROOT/(m+'-holdout.json')).exists():
            def load(mode):
                return json.loads((ROOT/(mode+'-holdout.json')).read_text('utf8'))
            hold = load(m)
            diff = np.array([a['best']-b['best'] for a,b in zip(hold,load('A'),strict=True)])
            full = rows['short']+hold
            print(m,'holdout',diff.sum(),interval(diff),'full',sum(r['best'] for r in full),
                  sum(bool(r['best']) for r in full),sum(r['repeats'] for r in full))


if __name__ == '__main__':
    report()
