"""Check the prediction path without installing hooks or changing the document."""
from threading import Event
from kana_rewriter.completion import blocks, load_predictor
from kana_rewriter.core import Config


def check(path='config.onnx-mail.toml'):
    cfg = Config.load(path)
    model = load_predictor(cfg)
    cancel = Event()
    for prompt in ('先日はご対応いただき誠に', 'いつも大変お世話に'):
        parts = tuple(blocks(model.generate(prompt, cancel), cfg.completion_max_chars))
        if not parts:
            raise RuntimeError(f'候補を取得できませんでした {prompt}')
        print(prompt, '→', ''.join(parts))
    # Named entities can legitimately fall below the probability threshold.
    prompt = '提出先は企画課です。なお、提出先は企'
    text = ''.join(blocks(model.generate(prompt, cancel), cfg.completion_max_chars))
    print(prompt, '→', text or '（候補なし）')


if __name__ == '__main__':
    import sys
    check(*sys.argv[1:])

