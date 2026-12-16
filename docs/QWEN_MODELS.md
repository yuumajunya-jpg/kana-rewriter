# 同梱モデルと利用条件

## Qwen3.5

[Qwen Team / Qwen3.5-0.8B-Base](https://huggingface.co/Qwen/Qwen3.5-0.8B-Base/tree/dc7cdfe2ee4154fa7e30f5b51ca41bfa40174e68) のモデルとトークナイザーは Apache License 2.0 に基づき配布します。全文は QWEN_LICENSE.txt に同梱しています。Liquid AI のモデルや学習済み重みは含みません。

kana-rewriter が行った変更は次のとおりです。業務文補完用に全24層の MLP に LoRA（Rank 16）を追加学習し、推論用グラフ model.onnx に組み込みました。[mradermacher による Q4_K_M](https://huggingface.co/mradermacher/Qwen3.5-0.8B-Base-GGUF/tree/d98ffedc21f95bcd34909d356dffa47cffcd0066) から入力埋め込みを embedding.q6 に抽出し、行列を ONNX Runtime 用に4ビットで再量子化して matrices.bin に格納しています。tokenizer.json は公式ファイルです。

追加学習に [Preferred Networks Japanese Mail Bench](https://huggingface.co/datasets/pfnet/japanese-mail-bench) の合成メール（Apache License 2.0）と自作の合成文を使用しました。データセットは同梱していません。

## zenz

[Miwa-Keita / zenz-v3.2-xsmall](https://huggingface.co/Miwa-Keita/zenz-v3.2-xsmall/tree/a5985b590c984e71d7d6088551aaec557508d4d2)（Miwa-Keita、azooKey）。
kana-rewriter では元の重みを ONNX に変換し、チャネル別 INT8 量子化を行い、トークナイザーを埋め込みました。
原モデルと変換後の `models/onnx/zenz.onnx` を [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) の下で配布します。
[ライセンス本文](https://creativecommons.org/licenses/by-sa/4.0/legalcode)
