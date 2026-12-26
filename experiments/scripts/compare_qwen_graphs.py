"""Compare warmed Qwen graphs on the same prompts in alternating order."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch
from threading import Event
from time import perf_counter

import numpy as np
import onnxruntime as ort

from kana_rewriter.core import Config
from kana_rewriter.qwen_onnx import QwenOnnx


def compare(prompts, candidate, repeats, custom_op=None, config='config.qwen-onnx.toml', save=None):
    cfg = Config.load(config)
    models = [QwenOnnx(cfg.completion_model_path, cfg)]
    options = ort.SessionOptions()
    if custom_op:
        options.register_custom_ops_library(str(Path(custom_op).resolve()))
    with patch.object(ort, 'SessionOptions', return_value=options):
        models.append(QwenOnnx(candidate, cfg))
    cancel = Event()
    for model in models:
        next(model.generate(prompts[0], cancel), None)
    times = np.empty((repeats, len(prompts), 2))
    differences = set()
    ids = [[m.tokenizer.encode(p, add_special_tokens=False).ids[-240:] for p in prompts]
           for m in models]
    print('different tokenizations', sum(a != b for a, b in zip(*ids)))
    masks = []
    for seq in ids:
        masks.append(np.array([any(len(p) < len(row) and row[:len(p)] == p
                                   for p in seq[max(0, i-4):i]) for i, row in enumerate(seq)]))
    for trial in range(repeats):
        for model in models:
            model.states.clear()
        for i, prompt in enumerate(prompts):
            outputs = [None, None]
            for j in ((0, 1) if (trial + i) % 2 == 0 else (1, 0)):
                start = perf_counter()
                outputs[j] = next(models[j].generate(prompt, cancel), None)
                times[trial, i, j] = (perf_counter() - start) * 1000
            if outputs[0] != outputs[1]:
                differences.add(i)
        print('trial', trial + 1, 'baseline/candidate P90 ms',
              np.percentile(times[trial], 90, axis=0).round(1))
    print('pooled baseline/candidate P50, P90, P95 ms')
    print(np.percentile(times, [50, 90, 95], axis=(0, 1)).round(1))
    if np.array_equal(*masks):
        for label, mask in [('hit', masks[0]), ('miss', ~masks[0])]:
            if mask.any():
                print(label, mask.sum(), 'P90', np.percentile(times[:, mask], 90, axis=(0, 1)).round(1))
    print('first output differences at indices', sorted(differences))
    if save:
        np.save(save, times)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate')
    parser.add_argument('replay')
    parser.add_argument('--repeats', type=int, default=2)
    parser.add_argument('--custom-op')
    parser.add_argument('--config', default='config.qwen-onnx.toml')
    parser.add_argument('--save', help='Save milliseconds by trial, prompt and model as .npy')
    args = parser.parse_args()
    with open(args.replay, encoding='utf8') as f:
        rows = json.load(f)
    if isinstance(rows[0], list):
        rows = rows[0]
    compare([row['prompt'] if isinstance(row, dict) else row for row in rows],
            args.candidate, args.repeats, args.custom_op, args.config, args.save)
