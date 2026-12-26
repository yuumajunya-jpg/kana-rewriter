"""Package the app and a prebuilt TSF DLL for an existing Windows Python environment."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def tsf_artifact(directory, source, build_script):
    manifest = ROOT / "build" / directory / "latest.json"
    build_info = json.loads(manifest.read_text(encoding="utf-8-sig"))
    dll_name = build_info["dll"]
    if not isinstance(dll_name, str) or Path(dll_name).name != dll_name or not dll_name.endswith(".dll"):
        raise RuntimeError("Invalid TSF build manifest")
    dll = manifest.parent / dll_name
    if not dll.is_file():
        raise RuntimeError(f"Build the TSF DLL first with scripts/{build_script}")
    source_hash = hashlib.sha256((ROOT / "native" / source).read_bytes()).hexdigest()
    if build_info.get("source_sha256") != source_hash:
        raise RuntimeError(f"TSF DLL is stale or has no source hash; run scripts/{build_script} again")
    return manifest, dll, dll_name


def package(output, model, model_format=None, model_name=None, *, onnx=False, bundle_models=False, lfm=False, qwen=False, office=False):
    if office and (model or model_format or model_name or onnx or bundle_models or lfm or qwen):
        raise ValueError("Use --office alone")
    if qwen and (model or model_format or model_name or onnx or bundle_models or lfm):
        raise ValueError("Use --qwen alone")
    if lfm and (model or model_format or model_name or onnx or bundle_models):
        raise ValueError("Use --lfm alone")
    if (onnx and (model or model_format or model_name)) or (bundle_models and not onnx):
        raise ValueError("Use --onnx [--bundle-models] separately from GGUF options")
    if sys.platform != "win32" or struct.calcsize("P") != 8 or sys.implementation.name != "cpython":
        raise RuntimeError("Run with 64-bit Windows CPython from the working environment")
    artifacts = [tsf_artifact("tsf-edit-probe", "tsf_edit_probe.cpp", "build_tsf_edit_probe.ps1"),
                 tsf_artifact("tsf-preview", "tsf_probe.cpp", "build_preview.ps1")]
    if model and not model.is_file():
        raise FileNotFoundError(model)
    if model_format and model_format not in {"jinen_v1", "jinen_v2", "zenz_v3_2", "chat"}:
        raise ValueError(f"Unsupported model format: {model_format}")
    if model_name:
        chosen = Path(model_name)
        if chosen.is_absolute() or ".." in chosen.parts or chosen.suffix != ".gguf":
            raise ValueError("Bundled model name must be a relative .gguf path")
    staging = (ROOT / "build").resolve()
    staging.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kana-package-", dir=staging) as temporary:
        if not Path(temporary).resolve().is_relative_to(staging):
            raise RuntimeError("Temporary bundle must remain inside build/")
        bundle = Path(temporary) / "kana-rewriter"
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages")
        shutil.copytree(ROOT / "kana_rewriter", bundle / "kana_rewriter", ignore=ignore)
        if office:
            for src, dest in [
                ("config.mini-office.toml", "config.toml"),
                ("docs/OFFICE_WINDOWS.md", "README.md"),
                ("docs/OFFICE_MODELS.md", "MODEL_LICENSES.md"),
                ("docs/APACHE-2.0.txt", "APACHE-2.0.txt"),
                ("scripts/check_mini_office.py", "check_mini_office.py"),
                ("setup-office.cmd", "setup-office.cmd"),
                ("requirements-onnx.txt", "requirements-onnx.txt"),
            ]:
                shutil.copy2(ROOT / src, bundle / dest)
            shutil.copy2(ROOT / "build/wheels/llama_cpp_python-0.3.36-py3-none-win_amd64.whl", bundle)
        elif qwen:
            config = (ROOT / "config.qwen-fast.toml").read_text("utf8")
            (bundle / "config.toml").write_text(config.replace("build/q08/", "models/qwen/"), "utf8")
            for src, dest in [("QWEN_WINDOWS.md", "README.md"), ("QWEN_MODELS.md", "MODEL_LICENSES.md"),
                              ("QWEN_LICENSE.txt", "QWEN_LICENSE.txt")]:
                shutil.copy2(ROOT / "docs" / "legacy" / src, bundle / dest)
            for name in ("requirements-onnx.txt", "setup-onnx.cmd"):
                shutil.copy2(ROOT / name, bundle / name)
        elif lfm:
            for src, dest in [
                ("config.lfm.toml", "config.toml"), ("docs/legacy/LFM_WINDOWS.md", "README.md"),
                ("docs/legacy/LFM_LICENSES.md", "MODEL_LICENSES.md"),
                ("docs/legacy/LIQUID_LICENSE.txt", "LIQUID_LICENSE.txt"),
                ("setup-lfm.cmd", "setup-lfm.cmd"), ("requirements-onnx.txt", "requirements-onnx.txt"),
            ]:
                shutil.copy2(ROOT / src, bundle / dest)
            shutil.copy2(ROOT / "build/wheels/llama_cpp_python-0.3.36-py3-none-win_amd64.whl", bundle)
        elif onnx:
            shutil.copy2(ROOT / "config.onnx.toml", bundle / "config.toml")
            shutil.copy2(ROOT / "docs/legacy/ONNX_WINDOWS.md", bundle / "README.md")
            shutil.copy2(ROOT / "docs/legacy/ONNX_LICENSES.md", bundle / "MODEL_LICENSES.md")
            for name in ("requirements-onnx.txt", "setup-onnx.cmd"):
                shutil.copy2(ROOT / name, bundle / name)
        else:
            shutil.copy2(ROOT / "config.example.toml", bundle / "config.toml")
            shutil.copy2(ROOT / "docs/legacy/WINDOWS_DISTRIBUTION.md", bundle / "README.md")
            shutil.copy2(ROOT / "docs/legacy/MODEL_LICENSES.md", bundle / "MODEL_LICENSES.md")
        for manifest, dll, dll_name in artifacts:
            target = bundle / "build" / manifest.parent.name
            target.mkdir(parents=True)
            shutil.copy2(dll, target / dll_name)
            shutil.copy2(manifest, target / "latest.json")
        (bundle / "models").mkdir()
        if office:
            for name in ("onnx/zenz.onnx", "minicpm5-ja/tokenizer.json",
                         "minicpm5-ja-q4.gguf", "mini-office.gguf"):
                target = bundle / "models" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / "models" / name, target)
        elif qwen:
            (bundle / "models/onnx").mkdir()
            shutil.copy2(ROOT / "models/onnx/zenz.onnx", bundle / "models/onnx")
            target = bundle / "models/qwen"
            target.mkdir()
            for name in ("tokenizer.json", "model.onnx", "matrices.bin", "embedding.q6"):
                shutil.copy2(ROOT / "build/q08" / name, target)
        elif lfm:
            (bundle / "models/onnx").mkdir()
            for name in ("onnx/zenz.onnx", "mail-june-avg.gguf"):
                shutil.copy2(ROOT / "models" / name, bundle / "models" / name)
        if bundle_models:
            destination = bundle / "models/onnx"
            destination.mkdir()
            for name in ("zenz.onnx", "rinna.onnx", "rinna-tokenizer.json"):
                shutil.copy2(ROOT / "models/onnx" / name, destination / name)
        if model:
            name = model_name or model.name
            target = bundle / "models" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(model, target)
            config = (bundle / "config.toml").read_text(encoding="utf-8")
            config = re.sub(r'^model_path\s*=.*$',
                            lambda _: 'model_path = ' + json.dumps("models/" + name.replace("\\", "/"),
                                                                   ensure_ascii=False),
                            config, flags=re.MULTILINE)
            chosen_format = model_format
            if chosen_format is None and name.startswith("jinen-v2-"):
                chosen_format = "jinen_v2"
            if chosen_format is not None:
                config = re.sub(r'^model_format\s*=.*$',
                                'model_format = ' + json.dumps(chosen_format),
                                config, flags=re.MULTILINE)
            (bundle / "config.toml").write_text(config, encoding="utf-8")
        (bundle / "launch.py").write_text(
            "from pathlib import Path\nimport os\nimport sys\n"
            "root = Path(__file__).resolve().parent\nos.chdir(root)\n"
            "sys.path.insert(0, str(root))\n"
            "if __name__ == '__main__':\n"
            "    import struct\n"
            "    if sys.version_info < (3, 11) or sys.platform != 'win32' or struct.calcsize('P') != 8:\n"
            "        raise SystemExit('Requires 64-bit Windows Python 3.11 or later')\n"
            "    from kana_rewriter.__main__ import main\n"
            "    raise SystemExit(main())\n", encoding="utf-8")
        (bundle / "start.cmd").write_text(
            '@echo off\r\ncd /d "%~dp0"\r\n'
            'if defined KANA_REWRITER_PYTHON goto custom\r\n'
            'if exist "%~dp0.venv\\Scripts\\python.exe" goto venv\r\n'
            'py -3 "%~dp0launch.py" --config "%~dp0config.toml" %*\r\ngoto done\r\n'
            ':venv\r\n"%~dp0.venv\\Scripts\\python.exe" "%~dp0launch.py" --config "%~dp0config.toml" %*\r\ngoto done\r\n'
            ':custom\r\n"%KANA_REWRITER_PYTHON%" "%~dp0launch.py" --config "%~dp0config.toml" %*\r\n'
            ':done\r\n'
            'if errorlevel 1 pause\r\n', encoding="ascii", newline="")
        for manifest, dll, dll_name in artifacts:
            packaged_dll = bundle / "build" / manifest.parent.name / dll_name
            subprocess.run([sys.executable, "-I", "-c", "import ctypes; "
                            f"ctypes.WinDLL({str(packaged_dll)!r})"], check=True, cwd=bundle, timeout=60)
        subprocess.run([sys.executable, "-I", str(bundle / "launch.py"), "--help"],
                       check=True, cwd=bundle, stdout=subprocess.DEVNULL, timeout=30)
        def digest(file):
            with file.open("rb") as stream:
                return hashlib.file_digest(stream, "sha256").hexdigest()

        hashes = {str(file.relative_to(bundle)).replace("\\", "/"):
                  digest(file)
                  for file in bundle.rglob("*") if file.is_file() and "__pycache__" not in file.parts}
        (bundle / "bundle-manifest.json").write_text(json.dumps({
            "requires_python": "3.12 (64-bit)" if onnx or lfm or qwen or office else ">=3.11 (64-bit)", "architecture": "win_amd64",
            "sha256": hashes}, indent=2), encoding="utf-8")
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            for file in bundle.rglob("*"):
                if file.is_file() and "__pycache__" not in file.parts:
                    mode = zipfile.ZIP_STORED if file.suffix in (".bin", ".q6", ".gguf") else zipfile.ZIP_DEFLATED
                    archive.write(file, file.relative_to(bundle.parent), compress_type=mode)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist/kana-rewriter-windows-x64.zip")
    parser.add_argument("--model", type=Path, help="Optional GGUF; confirm redistribution rights before sharing")
    parser.add_argument("--model-format", help="model_format to write when bundling a model")
    parser.add_argument("--model-name", help="Relative path for the bundled model inside models/")
    parser.add_argument("--onnx", action="store_true", help="Package the ONNX configuration and setup")
    parser.add_argument("--bundle-models", action="store_true", help="Include the prepared ONNX models")
    parser.add_argument("--lfm", action="store_true", help="Package zenz and the June LFM adapter")
    parser.add_argument("--qwen", action="store_true", help="Bundle Qwen ONNX and zenz")
    parser.add_argument("--office", action="store_true", help="Bundle MiniCPM5, office adapter and zenz")
    args = parser.parse_args()
    package(args.output.resolve(), args.model.resolve() if args.model else None,
            args.model_format, args.model_name, onnx=args.onnx, bundle_models=args.bundle_models, lfm=args.lfm, qwen=args.qwen, office=args.office)
