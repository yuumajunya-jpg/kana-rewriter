"""Regression tests for the packaged Qwen CPU predictor."""
from pathlib import Path
from threading import Event
import unittest

from kana_rewriter.completion import load_predictor
from kana_rewriter.core import Config, ConversionCancelled


class QwenRuntimeTests(unittest.TestCase):
    def test_configuration(self):
        cfg = Config.load('config.qwen-onnx.toml')
        self.assertTrue(cfg.completion_model_path.endswith('model.onnx'))
        self.assertEqual(cfg.completion_threads, 4)
        self.assertTrue(cfg.completion_context_kv)
        self.assertFalse(cfg.auto_replace_on_ime_commit)
        self.assertFalse(cfg.completion_lora_path)

    @unittest.skipUnless(Path('build/qwen-ort/embedding.q6').is_file(), 'local weights required')
    def test_runtime(self):
        cfg = Config.load('config.qwen-onnx.toml')
        model = load_predictor(cfg)
        cancel = Event()
        self.assertEqual(list(model.generate('', cancel)), [])
        self.assertEqual(model.states.maxlen, 4)
        stream = model.generate('いつも大変お世話に', cancel)
        self.assertTrue(next(stream))
        cancel.set()
        with self.assertRaises(ConversionCancelled):
            next(stream)
        self.assertEqual(len(model.states), 1)
        cancel.clear()
        self.assertEqual(list(model.generate('いつも大変お世話になって', cancel))[-1], 'おります。')
