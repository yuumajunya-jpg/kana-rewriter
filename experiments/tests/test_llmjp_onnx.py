"""Quick checks for the optional LLM-jp export toolchain and generated artifacts."""
from pathlib import Path
import unittest

try:
    import numpy as np
    from scripts.benchmark_llmjp_onnx import Predictor, blocks
    from scripts.benchmark_llmjp_kv import PrefixCache
    from scripts.benchmark_context import window_start
    from scripts.export_llmjp_onnx import quant_rows
except ImportError as exc:
    raise unittest.SkipTest(f'Optional ONNX export dependencies unavailable: {exc}') from exc


class PrefixCacheTests(unittest.TestCase):
    def test_context_anchor(self):
        start = window_start(None, 100, 32, 64)
        self.assertEqual(start, 68)
        self.assertEqual(window_start(start, 132, 32, 64), start)
        self.assertEqual(window_start(start, 134, 32, 64), 102)
        self.assertEqual(window_start(None, 8, 32, 64), 0)

    def test_rolling_window_tracks_each_append(self):
        start = None
        for end in range(100, 160, 2):
            start = window_start(start, end, 32, 32)
            self.assertEqual(start, end - 32)

    def test_retokenization_backspace_and_window_shift(self):
        cache = PrefixCache()
        empty = [np.empty((2, 1, 8, 0, 64), np.float32)]
        layers = [np.arange(2*8*4*64, dtype=np.float32).reshape(2, 1, 8, 4, 64)]
        ids = [1, 20, 30, 40]
        cache.store(ids, layers)
        ids.append(50)
        self.assertEqual(cache.lookup(ids, empty)[0], 4)
        for prompt, expected in [([1, 20, 30, 40], 3), ([1, 20, 30], 2),
                                 ([1, 20, 31, 42], 2), ([1, 30, 40], 0)]:
            pos, state = cache.lookup(prompt, empty)
            self.assertEqual(pos, expected)
            self.assertTrue(state[0].flags.c_contiguous)
            np.testing.assert_array_equal(state[0], layers[0][:, :, :, :expected, :])


class QuantizationTests(unittest.TestCase):
    def test_range_and_zero_rows(self):
        w = np.array([[0., 0., 0.], [-3., .12, 5.], [.01, .004, -.01]], np.float32)
        packed, scale = quant_rows(w)
        self.assertEqual(packed.dtype, np.int8)
        self.assertTrue(np.all(scale > 0))
        self.assertTrue(np.all(np.abs(packed * scale - w) <= scale / 2 + 1e-7))

    def test_exported_graphs(self):
        root = Path('models')
        if not (root / 'onnx-llmjp-extended/smooth.onnx').exists():
            self.skipTest('Local exports not installed')
        for name in ('extended', 'repeat'):
            path = root / f'onnx-llmjp-{name}' / 'smooth.onnx'
            if not path.exists():
                continue
            model = Predictor(path, 2)
            meta = model.session.get_modelmeta().custom_metadata_map
            self.assertEqual(meta['variant'], name)
            self.assertEqual(meta['precision'], 'smooth')
            self.assertEqual(model.session.get_providers(), ['CPUExecutionProvider'])
            self.assertEqual(len(model.empty), 12)
            prompt = 'この操作には管理者権限が必要で'
            self.assertEqual(len(list(model.steps(prompt, fixed=True))), 8)
            parts = list(blocks(model.steps(prompt)))
            self.assertTrue(''.join(parts).startswith('す'))
            self.assertEqual(parts, list(blocks(model.steps(prompt))))
