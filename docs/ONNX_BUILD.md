# Windows x64 向け ONNX 版の作成

配布 ZIP を利用する場合は [Windows での起動手順](ONNX_WINDOWS.md) を参照してください。
以下は配布物を作る人向けの手順です。Python 3.12 x64 でリポジトリのルートから実行します。

## モデルの準備

同梱版の `models/onnx` がある場合、この節を省略できます。
新たに変換する場合は、配布前に [モデルごとの条件](ONNX_LICENSES.md) を確認します。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-onnx.txt onnx safetensors ml_dtypes "transformers==5.27.1" sentencepiece torch
.\.venv\Scripts\hf.exe download Miwa-Keita/zenz-v3.2-xsmall --revision a5985b590c984e71d7d6088551aaec557508d4d2 --local-dir models/zenz-original
.\.venv\Scripts\hf.exe download rinna/japanese-gpt2-xsmall --revision 8e91527b3276e0565154935e84a08bf0137ed99f --include "*.json" "spiece.model" "model.safetensors" --local-dir models/rinna-original
.\.venv\Scripts\python.exe scripts/export_rinna_onnx.py --zenz models/zenz-original
.\.venv\Scripts\python.exe scripts/export_rinna_onnx.py models/rinna-original
.\.venv\Scripts\python.exe scripts/prepare_onnx.py models/rinna-original
.\.venv\Scripts\python.exe -m kana_rewriter.check_onnx config.onnx.toml
```

## ZIP の作成

リポジトリの README に従って TSF 用のビルド環境を用意します。
パッケージ作成時に DLL のソースハッシュと読み込みを検査します。

```powershell
.\scripts\build_tsf_edit_probe.ps1
.\scripts\build_preview.ps1
.\.venv\Scripts\python.exe scripts/package_windows.py --onnx --output dist/kana-rewriter-windows-x64-onnx.zip
.\.venv\Scripts\python.exe scripts/package_windows.py --onnx --bundle-models --output dist/kana-rewriter-windows-x64-onnx-models.zip
```

展開した同梱版で `setup-onnx.cmd` と `start.cmd --text てすと` を実行し、推論を確認します。
ソース版の `config.onnx.toml` は ZIP 内では `config.toml` になります。
