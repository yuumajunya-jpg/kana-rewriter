"""Exercise both local models without installing hooks or editing text."""
import sys
import threading

from .completion import Rinna, blocks, load_predictor
from .core import Config, Converter


def check(path):
    config = Config.load(path)
    converter = Converter(config)
    if config.completion_model_path.lower().endswith('.onnx'):
        print('zenz:', converter.convert('さんぽ', '明日は'))
        predictor = load_predictor(config)
        for prompt in ('いつも大変お世話に', 'いつも大変お世話になって'):
            prediction = ''.join(blocks(predictor.generate(prompt, threading.Event())))
            if not prediction:
                raise RuntimeError('Qwenの予測を取得できませんでした')
            print('Qwen:', prompt, '→', prediction)
        return
    model = Rinna(config.completion_model_path, config.inference_threads,
                  config.completion_onnx_path)
    left = '明日は'
    cancel = threading.Event()
    for reading in ('かいぎ', 'さんぽ'):
        text = converter.convert(reading, left)
        prediction = ''.join(blocks(model.generate(left + text, cancel,
                                                   left if config.completion_context_kv else '')))
        print(f'zenz: {text} / rinna: {prediction}')
    if not prediction:
        raise RuntimeError('rinnaの動作確認で予測を取得できませんでした')


if __name__ == '__main__':
    check(sys.argv[1])
