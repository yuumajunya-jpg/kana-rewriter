import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from kana_rewriter.core import Config
from scripts.package_windows import ROOT, package


class DistributionTests(unittest.TestCase):
    def test_onnx_config(self):
        cfg = Config.load(ROOT / 'config.onnx.toml')
        self.assertEqual(cfg.context_chars, 32)
        self.assertEqual(cfg.zenz_kv, 'context')
        self.assertTrue(cfg.completion_context_kv)
        self.assertEqual(Path(cfg.completion_onnx_path).parent, Path(cfg.completion_model_path))

    def test_no_mixed_formats(self):
        with self.assertRaises(ValueError):
            package(None, Path('foo.gguf'), onnx=True)
        with self.assertRaises(ValueError):
            package(None, None, bundle_models=True)

    @unittest.skipUnless((ROOT / 'build/tsf-preview/latest.json').is_file()
                         and (ROOT / 'build/tsf-edit-probe/latest.json').is_file(),
                         'Local TSF DLL builds required')
    def test_model_free_zip(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'test.zip'
            package(output, None, onnx=True)
            with zipfile.ZipFile(output) as archive:
                root = 'kana-rewriter/'
                files = json.loads(archive.read(root + 'bundle-manifest.json'))['sha256']
                self.assertFalse(any(name.startswith('models/') for name in files))
                self.assertIn('setup-onnx.cmd', files)
                self.assertIn('requirements-onnx.txt', files)
                for name, digest in files.items():
                    self.assertEqual(hashlib.sha256(archive.read(root + name)).hexdigest(), digest)
