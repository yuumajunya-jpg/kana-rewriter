from pathlib import Path
import unittest

from kana_rewriter.core import Config
from scripts.june_data import split_mail, points


class JuneTests(unittest.TestCase):
    def test_profile(self):
        june = Config.load('config.june.toml')
        old = Config.load('config.onnx-business-k.toml')
        self.assertEqual(june.model_path, old.model_path)
        self.assertEqual(june.context_chars, old.context_chars)
        self.assertEqual(june.completion_min_probability, old.completion_min_probability)
        self.assertFalse(june.completion_phrases or june.completion_business)
        self.assertIn('202606', june.completion_model_path)

    @unittest.skipUnless(Path('models/pfnet-mail.jsonl').exists(), 'PFN data not installed')
    def test_split_and_denominator(self):
        test, dev, train = split_mail('models/pfnet-mail.jsonl')
        self.assertEqual(list(map(len, (test, dev, train))), [50, 50, 400])
        flat = [s for group in (test, dev, train) for email in group for s in email]
        self.assertEqual(len(flat), len(set(flat)))
        rows=list(points(test))
        self.assertEqual(len(rows),400)
        self.assertEqual(sum(len(r) for _,_,r in rows),3738)
        self.assertTrue(all(a and b for _,a,b in rows))
