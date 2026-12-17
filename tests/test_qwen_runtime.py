"""Regression tests for the packaged Qwen CPU predictor."""
from pathlib import Path
from threading import Event
import unittest

from kana_rewriter.completion import load_predictor
from kana_rewriter.core import Config, ConversionCancelled


class QwenRuntimeTests(unittest.TestCase):
    def test_q6_embedding_width(self):
        import numpy as np
        from kana_rewriter.qwen_onnx import unpack_rows

        for width in (1024, 2048):
            rows = np.zeros((3, width // 256 * 210), dtype=np.uint8)
            blocks = rows.reshape(3, -1, 210)
            blocks[:, :, 192:208] = np.arange(1, 4)[:, None, None]
            blocks[:, :, 208:].view('<f2')[:] = 0.5
            result = unpack_rows(rows)
            self.assertEqual(result.shape, (3, width))
            for i in range(3):
                np.testing.assert_array_equal(result[i], -16 * (i + 1))

    def test_fast_configuration(self):
        cfg = Config.load('config.qwen-fast.toml')
        self.assertTrue(cfg.completion_adaptive_context)
        self.assertTrue(cfg.auto_replace_on_ime_commit)
        self.assertTrue(cfg.completion_context_kv)
        self.assertEqual(cfg.completion_min_probability, 0.15)
        self.assertTrue(cfg.completion_model_path.endswith('model.onnx'))

    def test_configuration(self):
        cfg = Config.load('config.qwen-onnx.toml')
        self.assertTrue(cfg.completion_model_path.endswith('model.onnx'))
        self.assertEqual(cfg.completion_threads, 4)
        self.assertTrue(cfg.completion_context_kv)
        self.assertFalse(cfg.auto_replace_on_ime_commit)
        self.assertFalse(cfg.completion_lora_path)

    @unittest.skipUnless(Path('build/q08/embedding.q6').is_file(), 'local weights required')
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
