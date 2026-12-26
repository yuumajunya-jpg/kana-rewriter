"""Two small business probes, never part of the training stream."""
import sys
from pathlib import Path

from scripts.benchmark_completion import cases
from scripts.compare_business_decoding import shared_decoder
from scripts.evaluate_context_lora import measure


def main(paths):
    for path in paths:
        model = shared_decoder(path)
        for key in ('repeat', 'reuse'):
            file = Path(f'tests/business_{key}_holdout.txt')
            prompts = [(a+b,c) for a,b,c in cases([file],None)]
            rows = measure(model,prompts)
            print(path, key, len(rows), 'shown', sum(bool(r['parts']) for r in rows),
                  'duplicates', sum(r['repeats'] for r in rows),
                  'expected prefix', sum(r['starts'] for r in rows),
                  'chars',sum(r['best'] for r in rows),flush=True)
        del model


if __name__ == '__main__':
    main([Path(s) for s in sys.argv[1:]])
