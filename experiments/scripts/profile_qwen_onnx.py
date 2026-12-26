"""Profile Qwen prefill and one cached step. Timings include profiler overhead."""
import argparse
import json
from collections import Counter
from pathlib import Path
from threading import Event
from unittest.mock import patch

import onnxruntime as ort

from kana_rewriter.core import Config
from kana_rewriter.qwen_onnx import QwenOnnx


def profile(graph, prompt):
    cfg = Config.load('config.qwen-onnx.toml')
    options = ort.SessionOptions()
    options.enable_profiling = True
    options.profile_file_prefix = str(Path('build') / 'qwen_profile')
    with patch.object(ort, 'SessionOptions', return_value=options):
        model = QwenOnnx(graph or cfg.completion_model_path, cfg)
    ids = model.tokenizer.encode(prompt, add_special_tokens=False).ids[-240:]
    if len(ids) < 2:
        raise ValueError('Need at least two tokens')
    cancel = Event()
    for _ in range(2):
        _, state = model.step(ids[:-1], 0, model.initial, cancel)
        model.step(ids[-1:], len(ids)-1, state, cancel)
    trace = model.session.end_profiling()
    print(trace)
    with open(trace, encoding='utf8') as f:
        events = json.load(f)
    runs = [e for e in events if e['name'] == 'model_run']
    for label, run in zip(('prefill', 'cached'), runs[-2:], strict=True):
        totals = Counter()
        start = run['ts']
        nodes = [e for e in events if e['cat'] == 'Node' and 'op_name' in e['args']
                 and start <= e['ts'] < start + run['dur']]
        # Sequential execution. Exclude child kernels already covered by Scan.
        end = start
        for node in sorted(nodes, key=lambda e: (e['ts'], -e['dur'])):
            if node['ts'] >= end:
                totals[node['args']['op_name']] += node['dur']
                end = node['ts'] + node['dur']
        print(label, 'ms', run['dur']/1000)
        for op, duration in totals.most_common(8):
            print(op, round(duration/1000, 2), f"{duration/run['dur']:.1%}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prompt')
    parser.add_argument('--graph')
    args = parser.parse_args()
    profile(args.graph, args.prompt)
