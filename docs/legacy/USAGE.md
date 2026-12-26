# 従来版の設定と操作記録

旧モデルや実験当時のパスを含みます。現行版は[こちら](../OFFICE_WINDOWS.md)。

## ソースから旧 rinna ONNX 版を起動する

同梱版の `models/onnx` とビルド済み DLL のフォルダー `build/tsf-edit-probe`、`build/tsf-preview` を、対応するソースの同じ場所にコピーします。
既存の仮想環境を変更したくない場合は別のフォルダーに展開してください。

```powershell
.\setup-onnx.cmd
.\.venv\Scripts\python.exe -m kana_rewriter --config config.onnx.toml
```

モデルを元の重みから変換する場合と配布 ZIP を作る場合は、[ONNX 版のビルド手順](ONNX_BUILD.md)を参照してください。

## 従来の GGUF 版のセットアップ

Windows 10/11、64ビットPython 3.11以上が必要です。
ビルド環境のないPCでは、[Windows配布版の手順](WINDOWS_DISTRIBUTION.md)を参照してください。

ソースから使う場合は、リポジトリのルートで次を実行します。

```cmd
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[local,desktop]" huggingface_hub
copy config.example.toml config.toml
.\.venv\Scripts\hf.exe download Miwa-Keita/zenz-v3.2-xsmall-gguf ggml-model-Q5_K_M.gguf --revision 4f5423f0fad41a73b1242eb96fe5c12ae4fdca83 --local-dir models/zenz-v3.2-xsmall
```

既存の`config.toml`は上書きせず、そのまま利用してください。
モデルのSHA256、jinenへの切り替えは[モデル資料](../../MODELS.md)を参照してください。
zenzは読み込み時にトークナイザーの設定名を上書きします。GGUFファイルは変更しません。
`llama-cpp-python 0.3.36`で動作確認済みです。構築にC++開発環境が必要になる場合があります。

プレビューと自動変換に使うDLLをPowerShellでビルドします。
既存のLLVM/MinGW環境、またはVisual StudioのC++開発環境とCMakeが必要です。

```powershell
.\scripts\build_tsf_edit_probe.ps1
.\scripts\build_preview.ps1
```

## 起動と操作

モデルだけの動作確認と、通常起動:

```cmd
.\.venv\Scripts\python.exe -m kana_rewriter --config config.toml --text "はいしゃ" --left-context "歯が痛いので、"
.\.venv\Scripts\python.exe -m kana_rewriter --config config.toml
```

| 操作 | 設定例のキー |
|---|---|
| カーソル左の区切りまで変換 | Ctrl+Enter |
| 選択範囲内のかなを変換 | Ctrl+Shift+Enter |
| 終了 | 起動端末でCtrl+C |

例: `さんぽ。│`にCtrl+Enter → `散歩。│`（│はカーソル）。
カーソル左の走査は、既定では漢字・カタカナ・「。」で止まります。
手動変換は標準Edit/RichEditをWin32 API、それ以外をUI Automation（UIA）で取得・部分置換します。
クリップボードは使いません。

日本語キーボードでは`hotkey_line = "半角全角"`、`hotkey_selection = "Shift+半角全角"`も指定できます。
半角全角キーはRaw Inputで実際の解放を確認してから適用します。
キーの競合は起動時にエラーになります。

### IME確定後の自動変換

`config.toml`で`auto_replace_on_ime_commit = true`にすると、Enterで確定した範囲だけをTSFで直接置換します。
既定は無効です。`--auto-replace-on-ime-commit` / `--no-auto-replace-on-ime-commit`で起動時だけ切り替えられます。

- 今回の確定文字列に漢字またはカタカナ（半角を含む）が1文字でもあれば、全体を変換済みとしてAIへ渡しません。`コーヒーをのむ`や`今日はいいてんき`はそのまま保持します。
- `こーひー`の長音、ひらがなの分離した濁点・半濁点は変換対象です。周囲の本文は除外判定に含めません。
- Ctrl+Enterによる確定では自動変換しません。この操作で変換を抑制する場合は、手動変換のキーを半角全角などへ変更してください。
- 推論中の入力・文書切り替えで中止します。失敗時の方式切り替えや文字の再送は行いません。

部分確定・マウス確定は動作保証の対象外です。書き込み結果が不明な場合は停止します。本文を確認して再起動してください。

### 入力中のプレビュー

通常起動で有効です。`--no-preview`または`preview_enabled = false`で無効化できます。
IME未確定入力の読みと変換結果を、角丸のない小窓に2段で表示します。ひらがなのまま変換不要な場合も、上下に同じ文字を表示します。
読みは推論を待たずに更新し、最初の候補ができるまでは読みだけを表示します。
自動変換が有効なときは、入力中の文字だけを変換・表示し、確定済み本文は前後の文脈として参照します。
最初の有効な入力位置を横方向の基準とし、縦方向の移動に追従します。画面端では作業領域内へ調整します。
同じ行にいる間はプレビューの大きさを縮めず、内容が増えたときだけ広げます。非表示になるか、別の行へ移動すると計測し直します。
候補更新中は直前の候補を維持し、確定・取消・入力先変更で非表示にします。
表示だけでは本文は変わりません。

TSFで未確定文字・位置を公開する64ビットアプリが対象です。
位置と前後の文脈をTSFの同じ読み取りセッションから取得します。
手動変換やIME確定後の自動変換を受け付けると、実行中のプレビュー推論を中断して本文の変換を優先します。
中断した途中結果は表示・適用せず、本文の変換が終わった後に新しい入力のプレビューを再開します。
中断はモデルの生成停止判定で行うため、実行中の入力処理やトークンの計算が終わるまで待つ場合があります。

### カーソル位置や変換候補から続きを予測する（任意）

[rinna GPT-2 xSmall](https://huggingface.co/rinna/japanese-gpt2-xsmall) を別の推論スレッドで動かします。
ソース版で次のコマンドを実行し、上記の手順で両方のDLLをビルドしてください。以前の編集DLLは更新が必要です。

```cmd
.\.venv\Scripts\python.exe -m pip install -e ".[completion]"
.\.venv\Scripts\hf.exe download rinna/japanese-gpt2-xsmall config.json model.safetensors spiece.model special_tokens_map.json tokenizer_config.json --revision 8e91527b3276e0565154935e84a08bf0137ed99f --local-dir models/japanese-gpt2-xsmall
```

`config.toml` に次の行を追加します。今回だけ試すには起動時に `--completion-model-path models/japanese-gpt2-xsmall` を指定します。

```toml
completion_model_path = "models/japanese-gpt2-xsmall"
```

モデルはローカルで読み込みます。左文脈（最大 `context_chars` 文字）と最新の変換候補から続きを生成し、読み取れる文字になった分から順に変換候補の直後に表示します。生成中でも Alt + Enter でその時点の表示分を確定できます。予測部分は共通の背景帯と青い文字色で示し、先頭4ブロックの末尾に `J` / `K` / `L` / `;` のキーラベルを表示します。句読点、8トークン、16文字のいずれかで止まります。次のトークンの推定確率が15%未満になると、その手前で予測を打ち切ります。先頭から基準を下回る場合は表示しません。
入力が変わると続きを消し、古い予測を中断します。

設定ファイルで表示量を調整できます。変更後はアプリを再起動してください。

- `completion_min_probability = 0.15`（0〜1）。候補を増やすには値を下げます。0で確率による打ち切りを無効にできます。この値は候補全体の正答率を表すものではありません。
- `completion_max_chars = 16`（1〜24の整数）。短い候補を好む場合は8などに下げます。上限を超えるトークンは表示しません。
- `completion_split_punctuation = true` で、先頭4ブロック以内の末尾に「です。」のように本文と句読点がまとまっている場合、本文だけを選べます。例として最初のブロックが「です。」なら Alt+J で「です」、Alt+Enter で「です。」を確定します。既定は false です。

IMEの未確定文字がないときも、カーソルの左側にある確定済みの文から続きを予測します。
このときはカーソル付近に予測だけを表示します。下記のキーで選んだ分だけをその位置に挿入し、左右の本文は残します。
文字を選択中の場合や、左文脈が空白だけの場合は表示しません。
未入力時の予測には、TSFでカーソル位置と左文脈を取得できる入力欄が必要です。`context_chars = 0` では未入力時の予測は行いません。

| キー | 確定する内容 |
|---|---|
| Alt + J / K / L / ; | 変換候補と、先頭からそれぞれ1 / 2 / 3 / 4ブロック |
| Alt + Enter | 変換候補と表示中の続きすべて |

たとえば「散歩」の直後に「に」「行き」「ます」「。」の4ブロックが続く場合、Alt + K で「散歩に行き」、Alt + Enter で「散歩に行きます。」が入ります。
通常のEnterでは続きを追加しません。予測用のキーは候補の表示中だけ登録します。ほかのアプリと競合したキーは使えません。

CPUが対応している場合は読み込み時に重みを8ビットに量子化して推論します。元のモデルファイルは変更しません。

IME入力中の予測確定は、TSFで単一の未確定範囲を取得でき、変換対象がその範囲内に収まる場合に使えます。
確定時に入力先や本文を照合できない場合、置換を中止します。IMEの確定だけが済んでいる場合があります。
`completion_model_path` を削除するか空文字列にすると無効になります。

## 設定と診断

全項目は[設定例](../../config.example.toml)を参照してください。
`--config`を省略すると設定ファイルを自動読込せず、プログラムの既定値を使います。
その場合の手動キーはCtrl+Alt+K / Ctrl+Alt+Jです。
zenzの左右文脈はそれぞれ`context_chars`文字まで（既定64）、jinenは左文脈だけを使います。
起動時に `--context-chars 16` を付けると、その回だけ文脈を16文字に制限できます。続き予測には左文脈と変換候補全体を渡します。変換候補の長さはこの設定で制限されません。

### 続き予測の精度と速度を選ぶ

`config.onnx.toml` は軽量な xSmall を使います。`config.onnx-small.toml` は続き予測だけを rinna Japanese GPT-2 Small に切り替えます。Small 用のモデルは通常の配布物には含まれません。手元で準備済みの場合は、次のコマンドで起動できます。

```powershell
python -m kana_rewriter --config config.onnx-small.toml
```

業務文向けの試用版 K（LLM-jp 3 150M）は、変換済みの `build/business-K` がある環境で
`python -m scripts.prepare_business_onnx` を実行してから
`python -m kana_rewriter --config config.onnx-business-k.toml` で起動できます。
連続入力では Small が優勢です。[評価結果と条件](../../experiments/docs/BUSINESS_LORA.md)を参照してください。

440M の業務文・反復対策版を試す場合は、モデル準備済みの環境で
`python -m kana_rewriter --config config.onnx-business-440.toml` を実行します。
[440M の比較と再実行方法](../../experiments/docs/BUSINESS_440.md)に、学習とモデル配置の手順があります。

同梱形式の ONNX トークナイザーでは、入力末尾の最大3トークンが語の途中かどうかを調べます。たとえば「問題ありませ」に対して「ありません」が有力なら、入力済みの部分を除いて「ん」から表示します。このときの確率は、末尾に合致する候補内で計算します。確定済みの本文は変更しません。

「ますます」「いろいろ」などを補完できるよう、同じ文字列が続いても一律には打ち切りません。Small では反復に対する補正を行いません。xSmall では予測の3トークン目から、直近の予測2トークンと同じ候補の点数を下げます。入力済みの本文は減点の対象外です。

Small を再作成する場合は、既存の `models/onnx/zenz.onnx` を残し、変換用の環境で以下を実行します。

```powershell
python scripts/export_rinna_onnx.py models/completion-eval/japanese-gpt2-small --output build/predict-small
Copy-Item models/onnx/zenz.onnx build/predict-small/zenz_eval_pc.onnx
python scripts/prepare_onnx.py models/completion-eval/japanese-gpt2-small --graphs build/predict-small --output models/onnx-small
python -m kana_rewriter.check_onnx config.onnx-small.toml
```

Small を準備済みなら、`python -m kana_rewriter --config config.onnx-hybrid.toml` で定型句を優先する試作版を起動できます。`completion_phrases = true` で定型句・文末の優先と3回目以降の反復の抑制が有効になります。定型句にはモデルの最低確率を適用しません。標準設定では無効です。[評価結果と制約](../../experiments/docs/COMPLETION_TRAINING_PLAN.md)も参照してください。

予測を比較するには、1行ずつ「左文脈|入力中の文字列|正解の続き」を記した UTF-8 ファイルを用意し、`python -m scripts.benchmark_completion config.onnx-small.toml cases.txt` を実行します。`selectable` は先頭1〜4ブロックまたは全文のうち、正解の先頭と一致する最長の文字数を各行で合計した値です。`median_ms` はモデル読み込みを除いた予測完了時間の中央値です。

### 続き予測のONNX版を試す

実験用のCPU版です。上記のrinna Japanese GPT-2 xSmallのモデルとトークナイザーを使います。変換用の環境には `onnx`、`onnxruntime`、`safetensors`、`numpy` が必要です。実行時には続き予測の依存パッケージに加え、`onnxruntime` が必要です。

```powershell
.\.venv\Scripts\python.exe scripts/export_rinna_onnx.py models/japanese-gpt2-xsmall
.\.venv\Scripts\python.exe -m kana_rewriter --config config.toml --completion-model-path models/japanese-gpt2-xsmall --completion-onnx build/rinna_eval_int.onnx --context-chars 16
```

FP32版は `build/rinna_eval_fp.onnx` を指定します。モデルフォルダーは実際の保存先に合わせてください。ONNX版も予測の途中で入力が変わると、その予測のKVキャッシュを破棄します。処理時間や候補の内容はCPU、文脈長、モデルの精度によって変わります。

### かな漢字変換もONNXで試す

実験用の `--zenz-onnx` で変換モデルを今回だけ切り替えます。続き予測用の `--completion-onnx` とは独立して指定できます。[測定条件と結果](ONNX_EXPERIMENT.md)に比較と制約をまとめました。

### 推論の設定

`inference_threads` で変換と続き予測の各モデルが使うCPUスレッド数を指定できます。既定の `0` は自動設定です。小型モデルで応答に時間がかかる場合は、`1` や `2` も試せます。変更後はアプリを再起動してください。

zenzのプレビュー結果と生成が完了した続き予測は、各モデルのメモリ内で直近16件まで、生成から15秒以内に限って再利用します。zenzは読みと左右の文脈、続き予測はモデルに渡す文字列全体が一致した場合に使います。確定時の入力先や編集範囲の確認は毎回行います。

変換は既定でローカルGGUFを直接読み込みます。旧設定の`backend = "llama_cpp"`は指定不要ですが、そのまま読み込めます。`backend = "http"`を指定した設定はエラーになります。

旧設定の`editor_worker = "python"`と`ime_commit_backend = "tsf"`は読み込み時に受け入れますが、指定は不要です。
C++編集、クリップボード編集、UIA自動変換は廃止しました。旧方式を明示した設定はエラーになります。

```cmd
python -m kana_rewriter --config config.toml --inspect
python -m kana_rewriter --config config.toml --debug
python -m kana_rewriter --config config.toml --timings
python -m kana_rewriter --config config.toml --diagnostic-log
```

`--inspect`は3秒後に入力欄の能力を確認します。本文を変更しません。
`--debug`と`--diagnostic-log`は対象の文章を含む診断を出力します。
AIなしの編集確認には`--benchmark-source "さんぽ" --benchmark-result "散歩"`を使えます。

