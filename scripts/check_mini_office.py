"""Verify both models and warm/cold predictions without installing hooks."""
from threading import Event
import sys

from kana_rewriter.completion import blocks, load_predictor
from kana_rewriter.core import Config


def main():
    from kana_rewriter.core import Converter
    cfg = Config.load(sys.argv[1])
    converted = Converter(cfg).convert("さんぽ", "明日は")
    if not converted:
        raise RuntimeError("かな漢字変換の結果がありません")
    print("zenz", converted, flush=True)
    model = load_predictor(cfg)

    def complete(prompt):
        text = "".join(blocks(model.generate(prompt, Event()), cfg.completion_max_chars))
        if not text:
            raise RuntimeError(f"候補が空です {prompt}")
        print(prompt, "→", text, flush=True)
        return text

    complete("皆様のご参加")
    prompt = "皆様のご参加を"
    cached = complete(prompt)
    model.llm.reset()
    if complete(prompt) != cached:
        raise RuntimeError("キャッシュ使用時と初回の候補が一致しません")


if __name__ == "__main__":
    main()
