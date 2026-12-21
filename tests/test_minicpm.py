import unittest
from threading import Event
from unittest.mock import Mock

from kana_rewriter.core import Config, ConversionCancelled
from kana_rewriter.minicpm import MiniCPM
from kana_rewriter.completion import PromptWindow


class MiniTests(unittest.TestCase):
    def setUp(self):
        self.model = MiniCPM.__new__(MiniCPM)
        self.model.reuse = True
        self.model.previous = []
        self.model.llm = Mock(n_tokens=5, input_ids=[0, 11, 12, 13, 14])

    def test_edit_and_backspace(self):
        for ids, n in [([0,11,12,17],3), ([0,11,12],2), ([0,20],1)]:
            self.model.llm.n_tokens = 5
            self.model._prefill(ids, Event())
            self.assertEqual(self.model.llm.n_tokens, n)
            self.model.llm.eval.assert_called_with(ids[n:])

    def test_long_window_only_uses_matching_input(self):
        first = self.model._window([0]+list(range(1,601)))
        following = self.model._window([0]+list(range(2,602)))
        self.assertEqual(following, first+[601])
        changed = self.model._window([0]+list(range(800,1500)))
        self.assertLessEqual(len(changed),488)
        self.assertEqual(changed,[0]+list(range(1500-len(changed)+1,1500)))

    def test_cancel_prefill(self):
        cancel = Event()
        self.model.llm.eval.side_effect = lambda ids: cancel.set()
        with self.assertRaises(ConversionCancelled):
            self.model._prefill(list(range(100)),cancel)
        self.assertEqual(self.model.llm.eval.call_count,1)

    def test_local_config(self):
        cfg = Config.load("config.mini-office.toml")
        self.assertTrue(cfg.completion_lora_path.endswith("mini-office.gguf"))
        self.assertTrue(cfg.completion_minicpm_tokenizer.endswith("tokenizer.json"))
        self.assertEqual(cfg.prediction_chars,128)
        self.assertEqual(cfg.context_chars,32)

    def test_adaptive_64_to_128(self):
        window = PromptWindow.for_config(Config.load("config.mini-office.toml"))
        text = ''.join(chr(0x4e00+i) for i in range(260))
        for end in range(1, 129):
            self.assertEqual(window.select(1, text[:end]), text[:end])
        for end in range(129, 194):
            self.assertEqual(window.select(1, text[end-128:end]), text[65:end])
        self.assertEqual(window.select(1, text[66:194]), text[130:194])
        self.assertEqual(window.select(1, text[67:195]), text[130:195])
        self.assertEqual(window.select(2, text[67:195]), text[131:195])

    def test_reuse_after_character_limit(self):
        window = PromptWindow.for_config(Config.load("config.mini-office.toml"))
        text = ''.join(chr(0x4e00+i) for i in range(520))
        def encode(end):
            return self.model._window([0]+list(map(ord, window.select(1,text[end-128:end]))))
        old = encode(512)
        self.model.llm.input_ids = old
        self.model.llm.n_tokens = len(old)
        self.model._prefill(encode(513), Event())
        self.model.llm.eval.assert_called_once_with([ord(text[512])])
