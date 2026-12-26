import base64
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts.recover_colab_adapters import HASHES, recover


class AdapterTests(unittest.TestCase):
    def test_verified_zip_only(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'model.ZIP'
            with ZipFile(source, 'w') as archive:
                archive.writestr('adapter_model.safetensors', b'test')
            dest = root / 'out'
            self.assertEqual(recover(source, dest), set())
            self.assertFalse(dest.exists())
            with patch.dict(HASHES, {hashlib.sha256(source.read_bytes()).hexdigest(): 'trial'}):
                self.assertEqual(recover(source, dest), {'trial'})
                self.assertEqual((dest / 'trial' / 'adapter_model.safetensors').read_bytes(), b'test')

    def test_standalone_adapter_with_untrusted_neighbor(self):
        buf = io.BytesIO()
        with ZipFile(buf, 'w') as archive:
            archive.writestr('metadata.json', '{}')
            archive.writestr('business.json', '{"texts":[]}')
            archive.writestr('../escape', 'ignore')
        raw = buf.getvalue()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            notebook = root / 'trial.ipynb'
            html = ['data:application/zip;base64,' + base64.b64encode(x).decode() + ' '
                    for x in [b'unverified', raw]]
            notebook.write_text(json.dumps({'cells': [{'outputs': [{'data': {'text/html': html}}]}]}))
            with patch.dict(HASHES, {hashlib.sha256(raw).hexdigest(): 'trial'}):
                self.assertEqual(recover(notebook, root), {'trial'})
                self.assertFalse((root / 'escape').exists())
                target = root / 'trial' / 'metadata.json'
                self.assertEqual((target.parent / 'business.json').read_text(), '{"texts":[]}')
                self.assertEqual(target.read_text(), '{}')
                target.write_text('changed')
                with self.assertRaises(FileExistsError):
                    recover(notebook, root)
