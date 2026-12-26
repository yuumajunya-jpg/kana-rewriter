# Windows 配布版のモデルと出典

## LFM2.5

[LiquidAI LFM2.5-1.2B-JP-202606-GGUF](https://huggingface.co/LiquidAI/LFM2.5-1.2B-JP-202606-GGUF) の公式 Q4_K_M を初回に取得します。ベースのファイルに変更はありません。配布する mail-june-avg.gguf は kana-rewriter が日本語業務文の予測用に追加学習し、平均化した別の LoRA アダプターです。Liquid のライセンス全文を LIQUID_LICENSE.txt に同梱しています。

学習には [Preferred Networks Japanese Mail Bench](https://huggingface.co/datasets/pfnet/japanese-mail-bench) の合成メールを使用しました（Apache License 2.0）。データセットは同梱していません。

## zenz

[Miwa-Keita / zenz-v3.2-xsmall](https://huggingface.co/Miwa-Keita/zenz-v3.2-xsmall/tree/a5985b590c984e71d7d6088551aaec557508d4d2)（Miwa-Keita、azooKey）。
kana-rewriter では元の重みを ONNX に変換し、チャネル別 INT8 量子化を行い、トークナイザーを埋め込みました。
原モデルと変換後の `models/onnx/zenz.onnx` を [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) の下で配布します。
[ライセンス本文](https://creativecommons.org/licenses/by-sa/4.0/legalcode)
