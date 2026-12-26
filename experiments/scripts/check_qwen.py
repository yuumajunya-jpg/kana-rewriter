"""Check Qwen model loading and adjacent predictions without editing any input field."""
from threading import Event
import sys
from kana_rewriter.completion import load_predictor, blocks
from kana_rewriter.core import Config


def check(path):
    cfg = Config.load(path)
    model = load_predictor(cfg)
    try:
        if model.llm.metadata['general.architecture'] != 'qwen35':
            raise RuntimeError('Expected Qwen3.5')
        seen = False
        for prompt in ('先日はご対応いただき誠に', 'いつも大変お世話に', 'いつも大変お世話になって'):
            text = ''.join(blocks(model.generate(prompt, Event()), cfg.completion_max_chars))
            print(prompt, '→', text or '（候補なし）')
            seen |= bool(text)
        if not seen:
            raise RuntimeError('全例で候補が空でした')
    finally:
        model.llm.close()


if __name__ == '__main__':
    check(sys.argv[1])
