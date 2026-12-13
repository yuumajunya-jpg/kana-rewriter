"""Compare rinna INT8 prediction after normal typing and typo correction."""
import csv
import os
import statistics
import threading
import time
from pathlib import Path

import numpy as np

from kana_rewriter.completion import Rinna, blocks


class BenchmarkRinna(Rinna):
    previous = None
    prefix = False

    def _onnx_tokens(self, ids, cancel, context_ids):
        if not self.prefix:
            yield from super()._onnx_tokens(ids, cancel, context_ids)
            return
        # Replicate the earlier full-prefix experiment for comparison only.
        cfg = self.config
        shape = (2, 1, cfg.n_head, 0, cfg.n_embd // cfg.n_head)
        cache = [np.empty(shape, dtype=np.float32)] * cfg.n_layer
        start = 0
        if self.previous:
            old, layers = self.previous
            n = len(os.path.commonprefix([old, ids[:-1]]))
            if n > 1:
                cache = [layer[:, :, :, :n, :] for layer in layers]
                start = n
        for step in range(8):
            feed = {f'past{i}': layer for i, layer in enumerate(cache)}
            feed['ids'] = np.asarray([ids[start:]], dtype=np.int64)
            feed['positions'] = np.arange(start, len(ids), dtype=np.int64)[None]
            start = len(ids)
            scores, *cache = self.session.run(None, feed)
            if step == 0:
                self.previous = ids.copy(), cache
            yield int(scores[0].argmax())


def main():
    model = BenchmarkRinna('models/completion-eval/japanese-gpt2-xsmall', 1,
                           'build/rinna_eval_int.onnx')
    cancel = threading.Event()
    with Path('build/context_rinna_long.csv').open(encoding='utf-8-sig') as f:
        cases = [r for r in csv.DictReader(f) if r['n'] == '16']
    modes = ['off', 'context_cold', 'context_append', 'context_typo', 'prefix_append', 'prefix_typo']
    rows = []
    list(blocks(model.generate('お世話になります', cancel)))
    for i, case in enumerate(cases):
        prompt = case['prompt']
        offset = i % len(modes)
        for mode in modes[offset:] + modes[:offset]:
            model._context_kv = model.previous = None
            model.prefix = mode.startswith('prefix')
            context = prompt[:16] if mode.startswith('context') else ''
            if mode.endswith(('append', 'typo')):
                prior = prompt[:-1] + ('あつい' if mode.endswith('typo') else '')
                it = blocks(model.generate(prior, cancel, context))
                next(it, None)
                it.close()
            before = model._context_kv
            start = time.perf_counter()
            it = blocks(model.generate(prompt, cancel, context))
            first = next(it, '')
            mid = time.perf_counter()
            answer = first + ''.join(it)
            end = time.perf_counter()
            rows.append(dict(i=i, mode=mode, prompt=prompt, target=case['target'], answer=answer,
                             hit=before is not None and before is model._context_kv,
                             match=len(os.path.commonprefix([answer, case['target']])),
                             first=(mid-start)*1000 if first else '', full=(end-start)*1000))
    with Path('build/rinna_context_kv.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    groups = [[r for r in rows if r['mode'] == mode] for mode in modes]
    shared = [i for i in range(len(cases)) if all(g[i]['first'] for g in groups)]
    print('shared', len(shared))
    for mode, group in zip(modes, groups):
        ts = sorted(group[i]['first'] for i in shared)
        print(mode, len(ts), statistics.median(ts), ts[int(.95*len(ts))],
              statistics.median(group[i]['full'] for i in shared),
              sum(r['hit'] for r in group), sum(bool(r['answer']) for r in group),
              sum(r['match'] for r in group), sum(r['match'] > 0 for r in group),
              [sum(a['answer'] != b['answer'] for a, b in zip(group, g)) for g in groups])


if __name__ == '__main__':
    main()
