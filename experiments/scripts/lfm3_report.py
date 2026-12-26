"""Summarize identical pause probes, including empty predictions."""
import json
from os.path import commonprefix
from pathlib import Path
from statistics import median


def score(rows):
    matches = []
    timed = []
    copied = 0
    for r in rows:
        text = r['text']
        expected = r['ref']
        matches.append(len(commonprefix([expected, text])))
        early = ''.join(c for t,c in r['chunks'] if t <= 2000)
        timed.append(len(commonprefix([expected, early])))
        copied += len(text) >= 6 and text[:6] in r['prompt']
    return dict(n=len(rows), chars=sum(matches), by2s=sum(timed),
                hits=sum(x > 0 for x in matches), long=sum(x >= 6 for x in matches),
                copied=copied, empty=sum(not r['text'] for r in rows),
                median_ms=median(r['ms'] for r in rows))


if __name__ == '__main__':
    prompts = json.loads(Path('build/lfm3-test.json').read_bytes())
    import sys
    for name in sys.argv[1:] or ['LFM3-base','lfm3-pause']:
        rows = [json.loads(s) for s in Path(f'build/pause-{name}-test.jsonl').read_bytes().splitlines()]
        assert [[r['prompt'],r['ref']] for r in rows] == prompts
        print(name,score(rows))
        for i in range(0,48,16):
            print(i,score(rows[i:i+16]))
