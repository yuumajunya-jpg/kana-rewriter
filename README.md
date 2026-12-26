# kana-rewriter

Windowsの入力欄で、日本語のかなをローカルAIで漢字かな交じり文へ変換するツールです。
手動ショートカット、EnterによるIME確定後の自動変換、入力中の変換プレビューに対応します。
Windows 配布版は zenz でかな漢字変換を行い、MiniCPM5 日本語版と業務混合 LoRA で続きを予測します。どちらもローカルで動作します。

## Windows で使い始める

[最新リリース](https://github.com/yuumajunya-jpg/kana-rewriter/releases/latest) の **kana-rewriter-windows-x64-minicpm5-office-models.zip** を新しいフォルダーに展開します。Python 3.12 x64 を用意し、初回は `setup-office.cmd`、以降は `start.cmd` を実行します。

[導入と操作](docs/OFFICE_WINDOWS.md) ／ [モデルとライセンス](docs/OFFICE_MODELS.md) ／ [前回の Qwen 版](https://github.com/yuumajunya-jpg/kana-rewriter/releases/tag/v0.1.0-tsf-direct.25)

入力中の文脈を64〜128文字の範囲で伸縮させ、計算済みの部分を再利用します。予測は最大24文字です。Alt+Enter で表示中の候補全体を採用できます。

ソースから試す場合は、配布版の models と build 内の TSF 用フォルダーを同じ配置にして、Python 3.12 の .venv に requirements-onnx.txt と配布版の llama_cpp_python ホイールをインストールします。`start-mini-office.cmd --check` で推論を確認し、`start-mini-office.cmd` で起動します。

## 開発・対応範囲

```powershell
python -m unittest discover -s tests -v
node --test tests/test_obsidian_trace.cjs
```

パスワード・読み取り専用欄は対象外です。独自エディターや管理者権限の入力欄など、対応しないアプリがあります。
合成アプリでの回帰試験と、実アプリ・実IMEでの互換性確認は別に行います。

[資料一覧](docs/README.md)から、[アーキテクチャ](docs/ARCHITECTURE.md)、[編集処理](docs/EDITOR_DETAILS.md)、
[TSF範囲検証](docs/TSF_RANGE_VALIDATION.md)、モデルライセンス、過去の調査記録を参照できます。
