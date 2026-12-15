"""Measure text selectable by one completion hotkey on left|input|reference rows."""
import argparse
from pathlib import Path
import statistics
import threading
import time

from kana_rewriter.completion import Rinna, blocks, left_context
from kana_rewriter.core import Config


def cases(files, offsets):
    seen = set()
    for path in files:
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip() or line.startswith(('[', '#')):
                continue
            left, text, reference = line.split('|')
            if not offsets:
                yield left, text, reference
                continue
            sentence = text + reference
            end = next((i + 1 for i, ch in enumerate(sentence) if i >= len(text) and ch in '。！？!?'), len(sentence))
            for offset in offsets:
                pos = end - offset
                if pos > 0:
                    row = left, sentence[:pos], sentence[pos:end]
                    if row not in seen:
                        seen.add(row)
                        yield row


def repeat_flag(prompt, prediction, reference):
    """Flag a new adjacent duplicate of 2+ chars absent at that position in the reference."""
    text = prompt + prediction
    expected = prompt + reference
    for end in range(len(prompt) + 1, len(text) + 1):
        for width in range(2, min(16, end // 2) + 1):
            word = text[end-width:end]
            if text[end-2*width:end-width] == word and expected[end-2*width:end] != word * 2:
                return True
    return False


def measure(config, files, offsets=()):
    model = Rinna(config.completion_model_path, config.inference_threads,
                  config.completion_onnx_path, config.completion_min_probability,
                  phrases=config.completion_phrases)
    cancel = threading.Event()
    times = []
    shown = total = useful = hits = repeats = 0
    for left, text, reference in cases(files, offsets):
        left = left_context(left, config.context_chars)
        start = time.perf_counter()
        stream = model.generate(left + text, cancel, left if config.completion_context_kv else '')
        parts = list(blocks(stream, config.completion_max_chars))
        times.append(1000 * (time.perf_counter() - start))
        shown += bool(parts)
        total += len(''.join(parts))
        repeats += repeat_flag(left + text, ''.join(parts), reference)
        choices = [''.join(parts[:i]) for i in (0, 1, 2, 3, 4, len(parts))]
        best = max(len(s) for s in choices if reference.startswith(s))
        useful += best
        hits += bool(best)
    print(f'cases={len(times)} shown={shown} chars={total} hits={hits} misses={shown-hits} selectable={useful} '
          f'repeat_flags={repeats} median_ms={statistics.median(times):.1f}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config')
    parser.add_argument('cases', type=Path, nargs='+')
    parser.add_argument('--offsets', type=int, nargs='+', help='cursor distances from sentence end')
    args = parser.parse_args()
    if args.offsets and min(args.offsets) < 1:
        parser.error('offsets must be positive')
    measure(Config.load(args.config), args.cases, args.offsets)
