# 6月版の業務文予測

対象は [LiquidAI/LFM2.5-1.2B-JP-202606](https://huggingface.co/LiquidAI/LFM2.5-1.2B-JP-202606)。
2026年6月発表の日本語向けモデルで、約11.7億パラメータ。
Colab T4 で学習した LoRA を [公式 Q4_K_M](https://huggingface.co/LiquidAI/LFM2.5-1.2B-JP-202606-GGUF) に読み込む。
重みは約731 MB、LoRA は約7.9 MB。Windows の CPU 上で実行する。入力履歴は学習に使っていない。

## 使い方

この作業環境では推奨の平均版を start-june-avg.cmd、標準学習版を start-june.cmd で起動する。既存のアプリを終了してから起動する。
start-june-avg.cmd --check で入力欄を書き換えずに予測を試せる。元の構成は start-llmjp-150m.cmd で起動できる。
変換用のモデルとその文脈長は K の設定のまま。続き予測には最大80文字の左文脈を使う。
候補の選択は従来どおり Alt+Enter で全体、Alt+J、K、L、セミコロンで途中まで。

## 学習と分割

[PFN Japanese Mail Bench](https://huggingface.co/datasets/pfnet/japanese-mail-bench) の
合成参照メール500通を独自に分割した。ライセンスは [Apache 2.0](https://huggingface.co/datasets/pfnet/japanese-mail-bench/blob/main/LICENSE)。
公式のメール作成ベンチマークとは異なる独自の補完実験である。このモデルは同データの一部を学習済みなので、
元のベンチマーク全体を未知データとして扱えない。

- 乱数シード931でメールをシャッフルし、400通を学習、50通を開発、50通を最終評価に使用。
- 16〜74文字の文を抽出し、プレースホルダーなどを含む文を除いた。全文の一致は評価、開発、学習の順に優先して重複を除外。似た定型表現は残る。
- 学習側の1,984文と合成テンプレートを混合。既存36文と、以前の業務文末評価90文と同一の文も除外した。
- 16層の各MLPの3投影にランク8、倍率2のLoRAを使用。AdamW、学習率0.00008、バッチ16。カーソル前後を独立にトークン化し、続きを予測する損失だけで更新。
- 標準は合成比率28%、最大8トークン。先頭重視は14%、最大5トークンで先頭の損失を3倍。拡張は社内文と報告文を増やした合成比率54%。先頭重視は320回、残りは400回更新。平均版は3条件の320回時点のLoRAのAとBをそれぞれ単純平均したもの。
- 開発用の50文、200地点では、標準の先頭一致が未調整274字から320回で568字、400回で557字。先頭重視は320回で514字、拡張は544字。母数は1,834字。
- 開発用99文、396地点に広げた比較は、標準320回1,228字、標準の224・320・400回の平均1,246字、標準と拡張の平均1,230字、3条件平均1,264字。母数は3,538字。いずれもGPU、最大12トークンの貪欲生成による先頭一致。

## Windowsの採点方法

同じ入力地点で先頭から一致し、実際に1回のキー操作で選択できる最長の文字数を合計した。
候補なしは0字。句読点の分割は両者とも有効。確率しきい値0.15、最大16文字、定型句の強制補完なし。
Kは既存ONNX INT8、6月版はGGUF Q4_K_MとLoRA。各方式のトークン分割、生成上限、ランタイムが異なる。
同一文の複数箇所で正解範囲が重なるため、合計は実際の打鍵削減数を表さない。

- 既存36文は残り12、8、5、3文字と、本文の約1/3、1/2地点。216地点、2,220文字。既に過去の実験で結果を確認している。
- PFNの評価用50通から各2文。残り9、5、3文字と、中間地点。400地点、3,738文字。
- 95%区間は既存36文は文単位、PFNはメール単位で両モデルの差を1万回再標本化。モデルの学習のばらつきは含まない。
- 待ち時間は最初のブロック取得または空応答まで。モデル起動と画面描画を除く。CPUはCore i7-1065G7、Kが2スレッド、6月版が4スレッド。並行作業負荷があり参考値。
## Windowsの結果

|評価|モデル|選択可能な一致字数|うち本文|文字単位の先頭一致|1字以上選択可能|全文末一致|応答中央値|
|---|---|---:|---:|---:|---:|---:|---:|
|PFN 400地点|K|838|82|975|242|160|12.5 ms|
|同上|標準|1301|155|1334|303|218|311.5 ms|
|同上|平均|1335|174|1368|307|223|306.1 ms|
|既存216地点|K|396|48|437|119|66|12.5 ms|
|同上|標準|447|62|472|131|64|220.6 ms|
|同上|平均|448|78|473|137|62|242.9 ms|

平均版の選択可能な一致字数の差は、PFNで+497字（95%区間+356〜+645）、既存で+52字（−61〜+167）。
PFNは学習と同じ出典であり、他の文体への改善幅は未確定。特に既存文の完全一致件数は減少した。
評価は入力停止後に生成を待った結果で、実際の採用率と入力時間短縮は未測定。
両モデルとも固有名詞や依頼内容を誤ることがある。役職・金額・期限などは確定前に確認する。

## 再現手順

既存のモデルと依存関係を含む作業環境向け。重みと評価ファイルは Git 管理外。
Python 3.12、llama-cpp-python 0.3.36、gguf 0.19.0 を使用。
PFN の data/test.jsonl はリビジョン dd2c9e1a34305a3fda977b36338edf66f09b29de から models/pfnet-mail.jsonl に保存する。
学習用の文除外ハッシュ生成には models/adapters/kana-business-H/business.json が必要。

1. python -m scripts.download_mail --june でベースモデルの取得と照合を行う。
2. python -m scripts.build_june を実行し、生成された build/train_june.py を Colab CLI の exec -f で T4 上に送る。--focus と --broad でも別々に生成し、同一セッションで順番に実行する。生成するたびにファイルを上書きする。
3. scripts/june_average.py を同じカーネルで実行し、/content/mail-june-320.npz と /content/mail-all.npz を models に回収する。学習環境での再現は GPU の数値誤差で結果が異なることがある。
4. 以下をリポジトリのルートで実行する。

~~~powershell
$env:PYTHONPATH="$PWD/models/completion-eval/deps"
$env:PYTHONUTF8=1
.venv/Scripts/python.exe -m scripts.export_mail_adapter models/mail-june-320.npz models/mail-june-320.gguf
.venv/Scripts/python.exe -m scripts.export_mail_adapter models/mail-all.npz models/mail-june-avg.gguf
foreach ($cfg in 'config.onnx-business-k.toml','config.june.toml','config.june-avg.toml') {
    .venv/Scripts/python.exe -m scripts.eval_june $cfg
}
.venv/Scripts/python.exe -m scripts.report_june
.venv/Scripts/python.exe -m scripts.report_june config.june-avg
~~~

標準の重みは mail-june-320.gguf、平均版は mail-june-avg.gguf。
それぞれ SHA-256 は 7bd4e28a2cfd38863d7a8d53e4d745901cd4ddc04ca587938a10339de6ca162d と
e1ac46614d27b45f4273b10171003ace461f4f32398553b3b50e383e449bff86。
