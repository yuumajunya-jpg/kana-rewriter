import threading
import unittest
from pathlib import Path

from kana_rewriter.business import formula, predict, reuse
from kana_rewriter.completion import blocks, load_predictor
from kana_rewriter.core import Config, ConversionCancelled


class BusinessTests(unittest.TestCase):
    def test_cancelled_formula(self):
        cancel = threading.Event()
        stream = predict('いつも大変お世話に', cancel, iter(()))
        self.assertEqual(next(stream), 'なって')
        cancel.set()
        with self.assertRaises(ConversionCancelled):
            next(stream)

    def test_specific_formulas_only(self):
        self.assertEqual(''.join(formula('どうぞよろしくお願いいた')), 'します。')
        self.assertFalse(formula('ご'))
        self.assertFalse(formula('本日の'))

    def test_reuse_only_unambiguous_value(self):
        self.assertEqual(reuse('受付場所は西館です。なお、受付場所は西'), ('館', 'です', '。'))
        self.assertFalse(reuse('受付場所は西館です。なお、受付場所は東'))
        self.assertFalse(reuse('受付場所は西館です。受付場所は東館です。受付場所は'))
        self.assertFalse(reuse('受付場所は西館です。送付先は'))

    def test_repetition(self):
        self.assertEqual(list(predict('ご案内', None, ['ご案内', 'ご案内します'])), [])
        self.assertEqual(list(predict('ます', None, ['ま', 'ます'])), ['ま', 'ます'])

    def test_independent_context(self):
        self.assertEqual(Config(context_chars=17).prediction_chars, 17)
        cfg = Config(context_chars=17, completion_context_chars=60)
        self.assertEqual((cfg.prediction_chars, cfg.context_chars), (60, 17))
        for value in (-1, 1001, True, '100'):
            with self.assertRaises(ValueError):
                Config(completion_context_chars=value)
        with self.assertRaises(ValueError):
            Config(completion_lora_path='orphan.gguf')

    @unittest.skipUnless(Path('models/LFM2.5-1.2B-JP-Q4_K_M.gguf').is_file(), 'Local LFM weights')
    def test_real_model_reset_and_cancel(self):
        cfg = Config.load('config.onnx-mail.toml')
        model = load_predictor(cfg)
        cancel = threading.Event()
        prompt = '先日はご対応いただき誠に'
        result = tuple(blocks(model.generate(prompt, cancel)))
        self.assertTrue(result)
        cancel.set()
        with self.assertRaises(ConversionCancelled):
            next(model.generate(prompt, cancel))
        cancel.clear()
        self.assertEqual(result, tuple(blocks(model.generate(prompt, cancel))))
