"""Compare deployed Qwen backends on identical prompts, alternating order."""
import json
import argparse
from pathlib import Path
from threading import Event
from time import perf_counter

import numpy as np

from kana_rewriter.completion import load_predictor
from kana_rewriter.core import Config


def compare(single=None):
    rows = json.loads(Path('build/qwen-ort/results-True.json').read_text('utf8'))[0]
    configs = [Config.load(f'config.qwen-{name}.toml') for name in ('onnx', 'finish')]
    for key in ('completion_threads', 'completion_context_kv', 'completion_min_probability'):
        assert getattr(configs[0], key) == getattr(configs[1], key)
    cancel = Event()
    if single:
        model = load_predictor(configs[int(single == 'gguf')])
        next(model.generate(rows[0]['prompt'], cancel), None)
        (model.states.entries if single == 'gguf' else model.states).clear()
        elapsed = []
        for row in rows:
            start = perf_counter()
            next(model.generate(row['prompt'], cancel), None)
            elapsed.append((perf_counter()-start)*1000)
        print(single, 'p50/p90/p95', np.percentile(elapsed, [50,90,95]).round(1))
        if single == 'gguf':
            model.llm.close()
        return
    ort, gguf = models = [load_predictor(c) for c in configs]
    times = np.empty((2, len(rows), 2))
    tokens = [ort.tokenizer.encode(r['prompt'], add_special_tokens=False).ids[-240:] for r in rows]
    print('tokenization differences', sum(ids != gguf.llm.tokenize(r['prompt'].encode(),
          add_bos=True, special=False)[-240:] for ids, r in zip(tokens, rows)))
    hit = np.array([any(len(p) < len(ids) and ids[:len(p)] == p for p in tokens[max(0,i-4):i])
                    for i, ids in enumerate(tokens)])
    for model in models:
        next(model.generate(rows[0]['prompt'], cancel), None)
    for trial in range(2):
        ort.states.clear()
        gguf.states.entries.clear()
        matched = np.zeros(2, int)
        differences = []
        for i, row in enumerate(rows):
            outputs = [None, None]
            for j in ((0, 1) if (trial+i)%2 == 0 else (1, 0)):
                start = perf_counter()
                outputs[j] = next(models[j].generate(row['prompt'], cancel), None)
                times[trial,i,j] = (perf_counter()-start)*1000
                matched[j] += bool(outputs[j] and row['ref'].startswith(outputs[j]))
            if outputs[0] != outputs[1]:
                differences.append(i)
        print('trial', trial+1, 'ONNX/GGUF p90', np.percentile(times[trial],90,axis=0).round(1),
              'reference prefix matches', matched, 'differences', differences)
        np.save('build/qwen_engine_ms.npy', times[:trial+1])
    for name, mask in [('all', np.ones(len(rows),bool)), ('hit',hit), ('miss',~hit)]:
        print(name, mask.sum(), 'p50/p90/p95 ONNX GGUF',
              np.percentile(times[:,mask], [50,90,95],axis=(0,1)).round(1))
    gguf.llm.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--single', choices=['onnx', 'gguf'])
    compare(parser.parse_args().single)
