"""Check the actual Q4_K_M and adapter pair, when installed."""
import unittest
from pathlib import Path
from threading import Event
from dataclasses import replace
from kana_rewriter.core import Config
from kana_rewriter.completion import load_predictor, blocks


class TestQwen(unittest.TestCase):
    def test_profiles(self):
        old = Config.load('config.lfm.toml')
        for profile in ('config.qwen.toml','config.qwen-finish.toml'):
            cfg = Config.load(profile)
            self.assertEqual(old, replace(cfg,completion_model_path=old.completion_model_path,
                                         completion_lora_path=old.completion_lora_path))
            self.assertTrue(cfg.completion_context_kv)
            self.assertFalse(cfg.completion_business or cfg.completion_phrases)

    @unittest.skipUnless(Path('models/qwen35-base.gguf').exists(), 'GGUF not installed')
    def test_state_reuse(self):
        cfg=Config.load('config.qwen.toml')
        model=load_predictor(cfg)
        try:
            self.assertEqual(model.llm.metadata['general.architecture'],'qwen35')
            self.assertEqual(model.llm.tokenize('よろしく'.encode()),[154309,149028])
            prompts=['いつも大変お世話に','いつも大変お世話になって','いつも大変お世話に']
            def predict(p):
                return ''.join(blocks(model.generate(p,Event()),cfg.completion_max_chars))
            reused=[predict(s) for s in prompts]
            self.assertTrue(reused[0])
            model.states=None
            self.assertEqual(reused,[predict(s) for s in prompts])
        finally:
            model.llm.close()
