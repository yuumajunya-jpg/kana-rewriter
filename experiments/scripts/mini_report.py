"""Compare the pilot and scale adapters on fixed local JSONL traces."""
import json
from pathlib import Path
from scripts.lfm3_report import score


def report(name, adjacent):
    suffix, file = ('adjacent','mini-held') if adjacent else ('test','lfm3-test')
    rows = [json.loads(s) for s in Path(f'build/pause-{name}-{suffix}.jsonl').read_bytes().splitlines()]
    assert [[r['prompt'],r['ref']] for r in rows] == json.loads(Path(f'build/{file}.json').read_bytes())
    print(name, suffix, score(rows), 'completed by 2s', sum(r['ms']<=2000 for r in rows))
    for category in ('。','、','other'):
        subset = [r for r in rows if (r['prompt'][-1] if r['prompt'][-1] in '。、' else 'other')==category]
        if subset:
            print(category,score(subset))


if __name__ == '__main__':
    for model in ('mini-pause','mini-scale'):
        for adjacent in (True,False):
            report(model,adjacent)
