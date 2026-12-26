import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.evaluate_business import business_groups, continuous, selection
from scripts.prepare_business_onnx import bundle_tokenizer


class BusinessTests(unittest.TestCase):
    def test_bundle_special_ids(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'tokenizer.json'
            tokens = [dict(id=i, content=str(i), special=True) for i in range(8)]
            source.write_text(json.dumps(dict(added_tokens=tokens)), encoding='utf8')
            with self.assertRaises(ValueError):
                bundle_tokenizer(root, root)
            tokens[1]['content'], tokens[2]['content'] = '<s>', '</s>'
            source.write_text(json.dumps(dict(added_tokens=tokens)), encoding='utf8')
            bundle_tokenizer(root, root)
            spec = json.loads((root / 'rinna-tokenizer.json').read_text('utf8'))
            self.assertEqual(spec['special_ids'], list(range(8)))
            self.assertEqual(spec['config']['n_head'], 8)
            self.assertEqual(json.loads(spec['tokenizer'])['added_tokens'], tokens)
            for width, layers in ((512,12), (1024,16), (1024,12)):
                cfg = dict(hidden_size=width, num_attention_heads=8, num_hidden_layers=layers)
                (root/'config.json').write_text(json.dumps(cfg), encoding='utf8')
                if (width,layers) == (1024,12):
                    with self.assertRaises(ValueError):
                        bundle_tokenizer(root, root)
                    continue
                bundle_tokenizer(root, root)
                config = json.loads((root/'rinna-tokenizer.json').read_text('utf8'))['config']
                self.assertEqual((config['n_embd'],config['n_layer']), (width,layers))

    def test_grouping_and_field(self):
        data = dict(texts=[f'こちらは業務文のサンプル{i}です。' for i in range(60)],
                    offsets=[9,6,3],details=[('担当者は','田中です。'),('担当者は田','中です。')]*24)
        groups = dict(business_groups(data))
        self.assertCountEqual(groups['business'],sum((groups[k] for k in ('external','internal','orders')),[]))
        self.assertEqual(len(groups['extra']),90)
        self.assertEqual(groups['field0'][0],('担当者は','田中'))
        self.assertEqual(groups['field1'][0],('担当者は田','中'))

    def test_punctuation_is_not_full_match(self):
        scores = selection([dict(parts=['です。'],best=0),dict(parts=['です。'],best=3)],
                           [('朝','ですが'),('昼','です。')])
        self.assertEqual((scores['split_chars'],scores['exact'],scores['by_remaining'][3]),(5,1,3))

    def test_same_continuous_prompts(self):
        class Fake:
            rinna = None
        texts = ['あ'*55,'い'*63]
        with patch('scripts.evaluate_business.predict',return_value=([],1.,2.)) as fn:
            for cached in (True,False):
                self.assertEqual(continuous(Fake(),texts,cached)['n'],20)
        calls = fn.call_args_list
        self.assertEqual([c.args[1] for c in calls[:20]],[c.args[1] for c in calls[20:]])
        self.assertIs(calls[0].args[2],calls[9].args[2])
        self.assertIsNot(calls[0].args[2],calls[10].args[2])
        self.assertIsNone(calls[-1].args[2])
