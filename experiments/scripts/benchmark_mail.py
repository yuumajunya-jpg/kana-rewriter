"""Replay selectable business completions using the same decoder as the preview."""
import argparse
import json
from pathlib import Path
from statistics import median
from threading import Event
from time import perf_counter

from kana_rewriter.core import Config
from kana_rewriter.completion import load_predictor, blocks, left_context, separate_punctuation
from scripts.benchmark_completion import repeat_flag


def lines(path):
    for line in Path(path).read_text('utf-8-sig').splitlines():
        if line.strip() and not line.startswith('['):
            yield line


def groups(fresh):
    if fresh:
        texts = list(lines('tests/business_mail_eval.txt'))
        for name, offsets in [('mail', (12, 8, 5, 3)), ('body', ())]:
            yield name, [('', s[:-d], s[-d:]) for s in texts
                         for d in offsets or (len(s)//2, len(s)*2//3)]
        return
    data = json.loads(Path('models/adapters/kana-business-H/business.json').read_text('utf8'))
    texts = data['texts'] + list(lines('tests/completion_business_extra.txt'))
    yield 'end', [('', s[:-d], s[-d:]) for s in texts for d in (9, 6, 3)]
    yield 'fields', [('', a, b.removesuffix('です。')) for a, b in data['details']]
    for file in ('models/completion-eval/cases-business-body', 'tests/completion_transfer',
                 'tests/repetition_stress', 'tests/repetition_intent', 'tests/business_reuse_holdout'):
        yield Path(file).name, [s.split('|') for s in lines(file+'.txt')]


def evaluate(model, rows, cfg):
    cancel = Event()
    results = []
    for left, typed, ref in rows:
        left = left_context(left, cfg.prediction_chars)
        prompt = left + typed
        start = perf_counter()
        stream = blocks(model.generate(prompt, cancel, left if cfg.completion_context_kv else ''),
                        cfg.completion_max_chars)
        head = next(stream, '')
        first = (perf_counter()-start)*1000
        parts = [head, *stream] if head else []
        if cfg.completion_split_punctuation:
            parts = separate_punctuation(parts)
        text = ''.join(parts)
        best = max(len(s) for n in (0, 1, 2, 3, 4, len(parts))
                   if ref.startswith(s := ''.join(parts[:n])))
        results.append(dict(prompt=prompt, ref=ref, text=text, best=best, first=first))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('configs', nargs='+')
    parser.add_argument('--fresh', action='store_true')
    args = parser.parse_args()
    for path in args.configs:
        cfg = Config.load(path)
        model = load_predictor(cfg)
        report = {}
        for name, rows in groups(args.fresh):
            results = report[name] = evaluate(model, rows, cfg)
            hits = sum(r['best'] > 0 for r in results)
            shown = sum(bool(r['text']) for r in results)
            print(path, name, len(rows), sum(r['best'] for r in results), hits, shown,
                  sum(r['text'].startswith(r['ref']) for r in results),
                  sum(repeat_flag(r['prompt'], r['text'], r['ref']) for r in results),
                  round(median(r['first'] for r in results), 1), flush=True)
        Path('build').mkdir(exist_ok=True)
        tag = '-fresh' if args.fresh else '-dev'
        Path('build', Path(path).stem+tag+'.json').write_text(
            json.dumps(report, ensure_ascii=False), 'utf8')
        del model


if __name__ == '__main__':
    main()
