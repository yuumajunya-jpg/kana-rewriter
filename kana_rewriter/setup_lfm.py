"""Fetch the pinned LiquidAI base and check both models without installing hooks."""
from hashlib import file_digest
from pathlib import Path
from threading import Event
from urllib.request import urlopen
from shutil import copyfileobj
from .core import Config, Converter
from .completion import load_predictor, blocks

REVISION = "448ba3f7d408c2f5c32cec8038612f7c1ed9f054"
DIGEST = "23d4d4060cb06463563f6e8644bbbc7d1cb0bfe4cf21d5edf3ccc6f515fd44bb"


def verify(path):
    with path.open("rb") as f:
        if file_digest(f, "sha256").hexdigest() != DIGEST:
            raise ValueError(f"Unexpected model SHA-256: {path}")


def setup():
    config = Config.load("config.toml")
    path = Path(config.completion_model_path)
    if path.exists():
        verify(path)
    else:
        url = f"https://huggingface.co/LiquidAI/LFM2.5-1.2B-JP-202606-GGUF/resolve/{REVISION}/{path.name}"
        partial = path.with_suffix(".gguf.part")
        print("Downloading LiquidAI Q4_K_M (731 MB)...", flush=True)
        with urlopen(url, timeout=120) as src, partial.open("wb") as dst:
            copyfileobj(src, dst, 1024*1024)
        verify(partial)
        partial.replace(path)
    print("zenz", Converter(config).convert("さんぽ", "明日は"))
    model = load_predictor(config)
    for prompt in ("いつも大変お世話に", "いつも大変お世話になって"):
        prediction = "".join(blocks(model.generate(prompt, Event()), config.completion_max_chars))
        if not prediction:
            raise RuntimeError("LFM returned an empty prediction")
        print("LFM", prompt, "→", prediction)


if __name__ == "__main__":
    setup()
