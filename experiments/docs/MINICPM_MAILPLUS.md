# MiniCPM5 日本語版の業務メール・研究開発向け学習

## データ

社内2,000例、社外2,000例、研究開発6,000例。1万例は文書数ではなく、入力と正解の組数。すべて読点（6,800例）と句点（3,200例）の直後で切り出した。既存のチャット、議事録、Kubernetes、Rust、Nablarchを学習には含めていない。

|出典|文書・課題数|補完例|
|---|---:|---:|
|PFN合成メール・社内|82|250|
|新規合成メール・社内|330|1,750|
|PFN合成メール・社外|52|161|
|新規合成メール・社外|345|1,839|
|科研費・研究開発|1,645|6,000|

[PFN Japanese Mail Bench](https://huggingface.co/datasets/pfnet/japanese-mail-bench) は Apache 2.0。前回の採用分を維持。新規分はサブエージェント3担当が執筆した架空のメールで、業務ログは含まない。scripts/extra_*.txt に1行1通で保存。テンプレート差し替えは使用していない。5文字の断片の集合による類似度、記号、評価文との一致、続きの重複を検査。675通から2,291か所の文末に向けて計3,589例を作成した。1文につき最大2例。

研究開発は[KAKEN 科学研究費助成事業データベース（国立情報学研究所）](https://kaken.nii.ac.jp/)をもとに作成。[hpprc/llmjp-kaken](https://huggingface.co/datasets/hpprc/llmjp-kaken) の train-00009、00010（全11分割）から、2016〜2024年度の形式の課題番号に限り、文を抽出・分割して加工した。[利用規程](https://support.nii.ac.jp/ja/kaken/about/terms)と[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)を参照。課題ごとの出典URLと原題は build/business-v2/rd.json に収録。題名のキーワードによる分類で、分野には重なりがある。文中の誤字や不自然な表現は残り得る。

|分野|例数|
|---|---:|
|計測・解析|1,073|
|機械・製造|1,044|
|電気・光学|1,042|
|材料・加工|1,041|
|建設・環境|971|
|エネルギー・熱|829|

## 再現手順

1. 既存の build/biz.json、build/business-v2/train-manifest.json と build/focus-test.json を用意。科研費の2ファイルを build/business-v2/kaken09.parquet、kaken10.parquet として保存する。
2. DuckDBを使える環境で python scripts/rd_corpus.py を実行し、python -m scripts.mailplus_prepare で学習例とColab実行用ファイルを作成する。
3. Colabで scripts/mini_load.py の後に build/mailplus-fit.py を実行。CLIの exec には --timeout 1800 を指定。/content/mini-mailplus.npz を回収する。
4. scripts/export_mail_adapter.py に取得したNPZ、models/mini-mailplus.gguf、--arch llama を渡す。Windowsの仮想環境で PYTHONPATH=models/completion-eval/deps を設定し、python -m scripts.focus_cpu mailplus --rd で実測。比較対象は base と focus に --rd --only-rd を指定して前回の60問に30問を追加。python scripts/mailplus_report.py で集計する。

## 評価条件

ベースは nazunaex/MiniCPM5-2B-ja-cpt-v1、MLPのLoRAはrank 8、alpha 16。最大127入力トークン＋BOS、予測32トークン。バッチ16、初期学習率0.00015、251ステップから0.00006。1周625ステップ、最大2周、125ステップごとに検証。1周以上経過し、250ステップ改善がなければ打ち切る。検証は社内20、社外20、研究開発30。選択基準は正解の先頭トークンの損失を3倍にした交差エントロピー。

テストは前回の60問に、学習・検証と課題番号が異なる研究開発30問を追加。従来の技術文書はfreee。正解が入力に含まれる場合が学習7件、研究開発テスト1件にあり、テストはその1件を除いた集計も行う。Windows CPU、Q4、末尾2トークンより前の入力は先に処理済み。実行時負荷で表示できる長さは変動する。前回と学習量、出典、検証構成、学習率の切り替えが異なるため、メール増量単独の因果効果は判定できない。

## 今回の保存状況

学習中に回収できた後半のチェックポイントを models/mini-mailplus.gguf に変換して試用可能にした。元の build/mini-mailplus.npz の SHA256 は 488A9D4836C0596B77273BFFC83FD35EEB0B8D3B4D27E02F518E87AAC83D4143。Colab側の最終更新はこのファイルの回収後で、回収前にセッションが終了した。最終版の評価値は不明。試用には try-mini-mailplus.cmd を使う。現行アプリのモデルは変更していない。

|テスト|学習前|前回667例|今回の途中版|
|---|---:|---:|---:|
|社内20問|12|12|6|
|社外20問|2|21|16|
|研究開発30問|48|39|41|
|研究開発29問（入力に正解全文がある問を除く）|21|20|19|
|従来の技術文書20問|2|9|2|

数値は先頭一致の合計文字数。メールと研究開発70問のうち6文字以上の一致は順に3件、5件、4件。全90問は build/mailplus-results.md に保存。
