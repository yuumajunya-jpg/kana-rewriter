# ONNX 配布版のモデル

モデル同梱版には次の 2 モデルが入っています。各ライセンスは該当するモデルとその変換物に適用されます。
モデルなし版にはこれらのファイルを含めていません。

## zenz

[Miwa-Keita / zenz-v3.2-xsmall](https://huggingface.co/Miwa-Keita/zenz-v3.2-xsmall/tree/a5985b590c984e71d7d6088551aaec557508d4d2)（Miwa-Keita、azooKey）。
kana-rewriter では元の重みを ONNX に変換し、チャネル別 INT8 量子化を行い、トークナイザーを埋め込みました。
原モデルと変換後の `models/onnx/zenz.onnx` を [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) の下で配布します。
[ライセンス本文](https://creativecommons.org/licenses/by-sa/4.0/legalcode)

## rinna

[rinna / japanese-gpt2-xsmall](https://huggingface.co/rinna/japanese-gpt2-xsmall/tree/8e91527b3276e0565154935e84a08bf0137ed99f)。
kana-rewriter では重みを ONNX に変換し、動的 INT8 量子化を行いました。
`models/onnx/rinna.onnx` と、語彙・設定をまとめた `models/onnx/rinna-tokenizer.json` に次のライセンスが適用されます。

MIT License

Copyright (c) rinna Co., Ltd.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
