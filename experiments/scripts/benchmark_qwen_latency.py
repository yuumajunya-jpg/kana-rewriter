"""Replay sequential prompts and time the first yield or abstention."""
import argparse
import json
from dataclasses import replace
from threading import Event
from time import perf_counter
from unittest.mock import patch

import numpy as np
import onnxruntime as ort

from kana_rewriter.core import Config
from kana_rewriter.qwen_onnx import QwenOnnx


def measure(cfg, prompts, spinning=None):
    # Override only the benchmark session, including any runtime default.
    session = ort.InferenceSession

    def create_session(path, options, **kwargs):
        if spinning is not None:
            options.add_session_config_entry('session.intra_op.allow_spinning', str(spinning))
        return session(path, options, **kwargs)

    with patch.object(ort, 'InferenceSession', create_session):
        model = QwenOnnx(cfg.completion_model_path, cfg)
    cancel = Event()
    next(model.generate(prompts[0], cancel), None)
    model.states.clear()
    outputs, times, groups = [], [], []
    original = model.step

    def timed_step(ids, offset, state, cancel):
        offsets.append(offset)
        return original(ids, offset, state, cancel)

    model.step = timed_step
    for prompt in prompts:
        cached = [ids for ids, _ in model.states]
        offsets = []
        start = perf_counter()
        outputs.append(next(model.generate(prompt, cancel), None))
        times.append((perf_counter() - start) * 1000)
        if offsets and offsets[0]:
            groups.append('hit')
        elif offsets and model.states and any(
            len(ids) > 1 and ids[:-1] == model.states[-1][0][:-1] for ids in cached
        ):
            groups.append('last-token-change')
        else:
            groups.append('other')
    groups = np.array(groups)
    print('spinning', spinning if spinning is not None else 'default',
          'abstentions', outputs.count(None))
    for label, mask in [('all', np.ones(len(times), bool)), ('hit', groups == 'hit'),
                        ('miss', groups != 'hit'), ('last-token-change', groups == 'last-token-change'),
                        ('other', groups == 'other')]:
        sample = np.array(times)[mask]
        if sample.size:
            print(cfg.completion_threads, label, len(sample), 'p50/p90/p95 ms',
                  np.percentile(sample, [50, 90, 95]).round(1))
    return outputs


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('replay', help='JSON array of prompt strings or [records, timings]')
    parser.add_argument('--threads', nargs='+', type=int, default=[4, 6])
    parser.add_argument('--spinning', nargs='+', type=int, choices=[0, 1],
                        help='one override per thread count, e.g. --threads 4 6 6 --spinning 1 1 0')
    args = parser.parse_args()
    with open(args.replay, encoding='utf8') as f:
        prompts = json.load(f)
    if args.spinning and len(args.spinning) != len(args.threads):
        parser.error('provide one --spinning value per thread count')
    if isinstance(prompts[0], list):
        prompts = prompts[0]
    if isinstance(prompts[0], dict):
        prompts = [row['prompt'] for row in prompts]
    cfg = Config.load('config.qwen-onnx.toml')
    reference = None
    for i, threads in enumerate(args.threads):
        result = measure(replace(cfg, completion_threads=threads), prompts,
                         args.spinning[i] if args.spinning else None)
        if reference is None:
            reference = result
        print('first output differences', sum(a != b for a, b in zip(reference, result)))
