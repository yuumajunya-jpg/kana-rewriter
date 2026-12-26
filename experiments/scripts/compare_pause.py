"""Paired comparison of 2-second prefix lengths, resampling whole mail documents."""
from collections import defaultdict
import numpy as np
from scripts.lfm3_data import cases, split_mail
from scripts.lfm3_report import Path, json, commonprefix


def read(name):
    path = Path(f'build/pause-{name}-test.jsonl')
    rows = [json.loads(s) for s in path.read_bytes().splitlines()]
    assert [[r['prompt'],r['ref']] for r in rows] == json.loads(Path('build/lfm3-test.json').read_bytes())
    return rows


def length(row):
    text = ''.join(c for t,c in row['chunks'] if t <= 2000)
    return len(commonprefix([row['ref'], text]))


if __name__ == '__main__':
    docs = defaultdict(set)
    for doc, p, s in cases(split_mail('models/pfnet-mail.jsonl')[0]):
        docs[p,s].add(doc)
    total = defaultdict(int)
    diffs = []
    for a,b in zip(read('mini-pause'), read('lfm3-pause')):
        doc, = docs[a['prompt'],a['ref']]
        diff = length(a)-length(b)
        diffs.append(diff)
        total[doc] += diff
    rng = np.random.default_rng(301)
    draws = rng.choice(list(total.values()), size=(10000,len(total))).sum(axis=1)
    print('Mini - LFM, 2s', sum(diffs), 'documents', len(total),
          'bootstrap 95%', np.percentile(draws, [2.5,97.5]))
    print('Mini wins/ties/LFM wins', [sum(np.sign(diffs)==s) for s in (1,0,-1)])
