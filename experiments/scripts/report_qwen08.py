"""Compare matched 2B and 0.8B runs, bootstrapping whole sentences and mails."""
import json
from pathlib import Path
import numpy as np


def compare(reference, candidate='ort08'):
    print(reference, 'vs', candidate)
    rng = np.random.default_rng(604)
    boot = np.zeros((10000, 2))
    total = np.zeros(2, dtype=int)
    for name in ('new', 'local', 'pfn'):
        runs = [json.loads(Path(f'build/{stem}-{name}.json').read_text('utf8'))
                for stem in (reference, candidate)]
        assert [(x['prompt'], x['ref']) for x in runs[0]] == [(x['prompt'], x['ref']) for x in runs[1]]
        scores = np.array([[r['best'] for r in rows] for rows in runs]).T
        if name == 'local':
            clusters = scores[:144].reshape(36,4,2).sum(1) + scores[144:].reshape(36,2,2).sum(1)
            body = scores[144:]
        else:
            clusters = scores.reshape(40 if name=='new' else 50,-1,2).sum(1)
            body = scores[3::4]
        print(name, len(scores), 'total', scores.sum(0), 'body', body.sum(0))
        total += scores.sum(0)
        boot += clusters[rng.integers(len(clusters), size=(len(boot),len(clusters)))].sum(1)
    print('total',total,'ratio',total[1]/total[0])
    print('95% percentile intervals, difference',np.percentile(boot[:,1]-boot[:,0],[2.5,97.5]),
          'ratio',np.percentile(boot[:,1]/boot[:,0],[2.5,97.5]))


if __name__ == '__main__':
    compare('ort2b')
    compare('ort08base')
