import unittest
from pathlib import Path
from kana_rewriter.core import Config
from scripts.scale_data import sentences
from scripts.benchmark_mail import lines


class ScaleTests(unittest.TestCase):
    def test_same_runtime_options(self):
        base = vars(Config.load('config.june-avg.toml'))
        for name in ('scale','half'):
            other = vars(Config.load(f'config.{name}.toml'))
            self.assertEqual([k for k in base if base[k]!=other[k]], ['completion_lora_path'])

    def test_holdout(self):
        unseen = list(lines('tests/mail_scale_holdout.txt'))
        self.assertEqual(len(set(unseen)),40)
        self.assertFalse(set(unseen).intersection(lines('tests/business_mail_eval.txt')))
        self.assertEqual(sum(17+len(s)//2 for s in unseen),1283)

    def test_filter(self):
        text='現在の作業計画について詳しく説明いたします。'
        self.assertEqual(list(sentences([{'content': '例文です。'+text+'本件の担当者は〇〇と申します。'}])),[text])

    def test_equal_weight_merge(self):
        try:
            import numpy as np
            from scripts.merge_scale import merge
        except ImportError:
            self.skipTest('GGUF tooling unavailable')
        a,b='test.lora_a','test.lora_b'
        rng=np.random.default_rng(3)
        l,r=[{a:rng.normal(size=(8,10)),b:rng.normal(size=(12,8))} for _ in range(2)]
        out=merge(l,r)
        np.testing.assert_allclose(out[b]@out[a],l[b]@l[a]+r[b]@r[a])
