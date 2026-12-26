# MiniCPM5 日本語版のメール・技術文書向け追加学習

ベースは nazunaex/MiniCPM5-2B-ja-cpt-v1 の 35cae0cfd295d36dc3116a8c1128f4cbb1250542。既存のアダプターは読み込んでいない。

|学習元|文書数|補完例|
|---|---:|---:|
|PFN 社内メール（合成）|82|250|
|PFN 社外メール（合成）|52|161|
|Nablarch|129|240|
|Rust 日本語訳|16|16|

PFNは乱数シード931で並べ、先頭400件を学習候補、続く50件を検証候補、末尾50件をテスト候補にした。技術文書の検証・テストにはfreeeを使用。各分野の検証20問、テスト20問は既存のbiz.jsonから選択。官公庁資料、チャット、議事録は含めていない。

MLPのgate、up、downにrank 8、alpha 16のLoRAを適用。入力は直近127トークンとBOS、正解は先頭32トークンまで。先頭の正解トークンを3倍に重み付けした交差エントロピーを使用。バッチ16、初回の学習率0.00015、2周目以降0.00006。

|ステップ|検証損失|
|---:|---:|
|0|3.62957|
|21|3.11859|
|42（採用）|3.02089|
|63|3.07378|
|84|3.11074|
|105|3.27351|
|126|3.31499|

## 再実行

1. 既存の build/biz.json、build/business-v2 内の候補ファイルと収集済み資料を用意し、scripts/focus_prepare.py を実行する。学習例は build/business-v2/train-manifest.json で確認できる。
2. Colab T4で scripts/mini_load.py、build/focus-fit.py の順に実行し、/content/mini-focus.npz を build に回収する。
3. scripts/export_mail_adapter.py build/mini-focus.npz models/mini-focus.gguf --arch llama で変換する。
4. Windowsで PYTHONPATH を models/completion-eval/deps に設定し、仮想環境の Python から -m scripts.focus_cpu base と -m scripts.focus_cpu focus を順に実行する。過去の build/biz-cpu.jsonl と合わせて scripts/focus_report.py で集計する。

試用は try-mini-focus.cmd から行う。通常のアプリ設定は変更していない。
