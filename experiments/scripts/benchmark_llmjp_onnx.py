"""Measure CPU completion latency with caching and compare quantized predictions."""
import argparse
from pathlib import Path
import json
from time import perf_counter
import threading
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from kana_rewriter.completion import Rinna, blocks
from scripts.benchmark_completion import cases, repeat_flag


class Predictor:
    def __init__(self, path, threads):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.rinna = None
        self.cancel = threading.Event()
        if path.name == 'rinna.onnx':
            self.rinna = Rinna(str(path.parent), threads, str(path), .15)
            self.session = self.rinna.session
            self.tok = self.rinna.tokenizer
        else:
            self.session = ort.InferenceSession(str(path), opts, providers=['CPUExecutionProvider'])
            self.tok = Tokenizer.from_file(str(path.parent / 'tokenizer.json'))
        self.empty = [np.empty((2, 1, i.shape[2], 0, 64), np.float32)
                      for i in self.session.get_inputs()[2:]]

    def steps(self, prompt, fixed=False, prefix_cache=None, *, fallback=None):
        if self.rinna and prefix_cache is not None:
            raise ValueError('Prefix experiment requires LLM-jp')
        if self.rinna and not fixed:
            yield from self.rinna.generate(prompt, self.cancel)
            return
        ids = self.tok.encode(prompt, add_special_tokens=False)
        ids = ([self.rinna.config.bos_token_id] + ids if self.rinna else [1] + ids.ids)
        cache, pos = self.empty, 0
        if prefix_cache is not None:
            pos, cache = prefix_cache.lookup(ids, self.empty)
        if not fixed:
            prefix = self.tok.decode(ids[1:], skip_special_tokens=False)
        for step in range(8):
            feed = {f'past{i}': c for i, c in enumerate(cache)}
            feed.update(ids=np.array([ids[pos:]], np.int64),
                        positions=np.arange(pos, len(ids), dtype=np.int64)[None])
            scores, *cache = self.session.run(None, feed)
            if prefix_cache is not None and step == 0:
                prefix_cache.store(ids, cache)
            pos = len(ids)
            token = int(scores[0].argmax())
            ids.append(token)
            if fixed:
                yield token
                continue
            if token < 7:
                break
            weights = np.exp(scores[0] - scores[0, token])
            if weights.sum() > 1 / .15:
                if fallback is not None:
                    fallback(weights)
                break
            decoded = self.tok.decode(ids[1:], skip_special_tokens=False)
            if not decoded.startswith(prefix):
                break
            yield decoded[len(prefix):]


def percentile(values):
    return np.round(np.percentile(values, [50, 95]), 3).tolist() if values else None


def bench(path, threads, rows, rounds):
    start = perf_counter()
    model = Predictor(path, threads)
    load = perf_counter() - start
    for prompt, _ in rows[:4]:
        list(model.steps(prompt, True))
        list(blocks(model.steps(prompt)))
    first, total, fixed1, fixed8 = [], [], [], []
    predictions = []
    for run in range(rounds):
        for prompt, reference in rows:
            t0 = perf_counter()
            stream = blocks(model.steps(prompt))
            part = next(stream, '')
            if part:
                first.append((perf_counter() - t0)*1000)
            parts = [part, *stream] if part else []
            total.append((perf_counter() - t0)*1000)
            if not run:
                out = ''.join(parts)
                choices = [''.join(parts[:i]) for i in (0, 1, 2, 3, 4, len(parts))]
                best = max(len(s) for s in choices if reference.startswith(s))
                predictions.append((out, best, repeat_flag(prompt, out, reference)))
            t0 = perf_counter()
            stream = model.steps(prompt, True)
            next(stream)
            fixed1.append((perf_counter() - t0)*1000)
            list(stream)
            fixed8.append((perf_counter() - t0)*1000)
    summary = dict(model=str(path), threads=threads, size=path.stat().st_size, load_s=round(load, 3),
                   cases=len(rows), rounds=rounds, first_ms=percentile(first), total_ms=percentile(total),
                   fixed1_ms=percentile(fixed1), fixed8_ms=percentile(fixed8),
                   shown=sum(bool(s) for s, _, _ in predictions),
                   hits=sum(bool(n) for _, n, _ in predictions),
                   selectable=sum(n for _, n, _ in predictions),
                   repeats=sum(flag for _, _, flag in predictions))
    return summary, predictions


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('models', nargs='+', type=Path)
    p.add_argument('--cases', type=Path, nargs='+', default=[Path('tests/completion_transfer.txt'),
                                                           Path('tests/completion_blind.txt')])
    p.add_argument('--threads', type=int, default=2)
    p.add_argument('--rounds', type=int, default=2)
    p.add_argument('--report', type=Path, default=Path('build/llmjp-bench.json'))
    args = p.parse_args()
    rows = [(left[-32:] + text, ref) for left, text, ref in cases(args.cases, ())]
    records, fp = [], {}
    for path in args.models:
        result, predictions = bench(path, args.threads, rows, args.rounds)
        if path.stem == 'fp32':
            fp[path.parent] = predictions
        elif path.parent in fp:
            paired = list(zip(fp[path.parent], predictions))
            result.update(identical=sum(a[0] == b[0] for a,b in paired),
                          better=sum(a[1] < b[1] for a,b in paired),
                          worse=sum(a[1] > b[1] for a,b in paired))
        print(json.dumps(result), flush=True)
        records.append(result)
        args.report.write_text(json.dumps(dict(ort=ort.__version__, cases=list(map(str, args.cases)),
                                               results=records), indent=2), encoding='utf8')
