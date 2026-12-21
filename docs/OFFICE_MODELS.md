# 同梱モデルと出典

## MiniCPM5 日本語版

[OpenBMB MiniCPM5-2B](https://huggingface.co/openbmb/MiniCPM5-2B) を日本語で継続学習した [nazunaex/MiniCPM5-2B-ja-cpt-v1](https://huggingface.co/nazunaex/MiniCPM5-2B-ja-cpt-v1/tree/35cae0cfd295d36dc3116a8c1128f4cbb1250542) の重みとトークナイザーを使用しています。kana-rewriter で重みを GGUF に変換し、Q4_K_M に量子化しました。業務文の続き予測用に MLP 全42層で学習した Rank 8 の LoRA は mini-office.gguf として別に読み込みます。配布する MiniCPM5 モデル、トークナイザー、追加アダプターには Apache License 2.0 を適用します。全文は APACHE-2.0.txt に同梱しています。

## 追加学習データ

学習元の文章を抽出して入力と続きに分割し、合成した業務文と合わせて使用しました。学習データそのものは同梱していません。

- [LLM-jp magpie-sft-v1.0](https://huggingface.co/datasets/llm-jp/magpie-sft-v1.0/tree/4f949e18cfa01d99abe6f92e5629157d69737e6d) および [Preferred Networks Japanese Mail Bench](https://huggingface.co/datasets/pfnet/japanese-mail-bench)（Apache License 2.0）
- [matsuxr JaGovFaqs-22k](https://huggingface.co/datasets/matsuxr/JaGovFaqs-22k/tree/a9fd35ae0f7d984cef7c054cfa6ae68bc7b5d354)（各官公庁のFAQ）、[フリー株式会社 アクセシビリティー・ガイドライン](https://github.com/freee/a11y-guidelines/tree/bc24ea044958a6c658c8e0d1f376079bb069703d)、[NVIDIA Nemotron-PII-Japan](https://huggingface.co/datasets/nvidia/Nemotron-PII-Japan/tree/a074898c902870f2830b521cfac8a1482515374f)（[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)）

## zenz

[Miwa-Keita / zenz-v3.2-xsmall](https://huggingface.co/Miwa-Keita/zenz-v3.2-xsmall/tree/a5985b590c984e71d7d6088551aaec557508d4d2)（Miwa-Keita、azooKey）。
kana-rewriter では元の重みを ONNX に変換し、チャネル別 INT8 量子化を行い、トークナイザーを埋め込みました。
原モデルと変換後の `models/onnx/zenz.onnx` を [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) の下で配布します。
[ライセンス本文](https://creativecommons.org/licenses/by-sa/4.0/legalcode)
