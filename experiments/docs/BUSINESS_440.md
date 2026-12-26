# LLM-jp 3 440M の入力補完実験

## Colab 追加実験 F

T4 で合成業務文を中心に16例×256更新（延べ4,096例）。ベースから独立に開始し、
複数の入力位置に対する損失に加え、誤った反復へのペナルティを一部の例に適用した。
シード8531。学習途中の96更新と最終256更新を保存した。

新規業務文24文で末尾20文字を2文字ずつ進めた240地点。
GPUの非量子化モデルで最大7トークンを貪欲生成し、先頭一致長を文字単位で集計。
下記のCPU評価とは文章、単語途中の処理、候補の選択単位が異なる。

|更新|一致文字数|1字以上|3字以上|文末まで一致|
|---|---:|---:|---:|---:|
|0|214|58|25|9|
|96|220|75|30|22|
|256|241|79|33|20|

出力付きノートブックまたは個別ZIPは `python -m scripts.recover_colab_adapters FILE --dest models/adapters`
でSHA-256照合後に展開できる。CPU評価は未実施。

## 実施内容

[公式モデル](https://huggingface.co/llm-jp/llm-jp-3-440m) のリビジョン
`0bfbf24efdcc5e4c57327e9c52e8cd832637adc2` を使用した。重みの SHA-256 は
`7aa49bb7535406e3d900f7d7e66b43f9cf00d740f2aa61fd57c0230900eb81bd`。
全16層の7投影に LoRA（ランク16、α32）を適用。CPU で各条件ともベースから独立に64回更新した。
先頭最大4トークンで損失を計算し、最初の2トークンで予測を外した箇所の重みを2倍にした。
150M K は過去の学習を引き継いでおり、データと更新数が異なる。

- hard は合成業務文320例と一般文192例。単語にまたがる入力位置も扱う。
- repeat は業務文の補完位置を前に寄せ、一般文のうち64例ずつを文脈内の名詞の再利用と意図的な反復に置換した。
- stop は repeat の各バッチに最大2例を追加。正解が次の語に移る場合だけ、同じ語の再出力に対する損失を加えた。推論後の重複削除は行わない。

## 評価条件

[前回の比較](BUSINESS_LORA.md)と同じく文末は90文×3地点で句読点分割あり、
連続は24文×10地点で分割なし、業務本文は左文脈と変換中の文字列を分けた48件で分割あり。
いずれも選択可能な正解の文字数。反復は20件で新たな連続重複を検出した件数（少ないほど良い）、
意図は16件で期待した続きに一致した件数。自動検出には自然な別表現も含まれ得る。

|モデル|文末|連続|業務本文|反復|意図|
|---|---:|---:|---:|---:|---:|
|GPT-2 Small|656|484|126|6|11|
|150M ベース|680|414|未測定|6|8|
|150M K|725|416|69|5|13|
|440M ベース|670|404|93|7|10|
|440M hard INT8|739|431|102|9|10|
|440M hard W4|769|403|116|10|10|
|440M hard W4A8設定|770|410|未測定|10|10|
|440M repeat INT8|713|471|124|10|10|
|440M stop INT8|714|409|118|3|11|
|440M blend INT8|693|458|134|4|11|

blend は repeat と stop の重みの差分を50%ずつ足し、単一モデルに統合したもの。
Small 比で業務本文は8字増えたが、48件の再標本化による差の95%区間は−29〜49字。
連続入力は26字少ない。既存の評価を反復した探索結果であり、標準設定は変更しない。

追加で作成した業務文では、連続重複を止めたい10件での重複検出数と、
意図的な再利用10件で期待した語から始まった件数を確認した。
Small は1件と5件、K は2件と9件、repeat は3件と10件、stop は0件と8件、blend は0件と10件。
blend は前者で9件に候補を表示し、正解の続き全体が一致したものは0件。
後者は期待した語に続いて余分な重複が検出された例が3件ある。

## 速度

CPU 2スレッド。連続入力で最初のブロックまたは打ち切りを判断する時間と生成完了までの時間。
各値は中央値 / 95パーセンタイル（ms）。画面描画、かな変換、モデル読み込みは含まない。
W4 と W4A8設定は MatMulNBits の accuracy_level を1と4に指定したもの。
実際に使われるカーネルは実行環境による。埋め込みはどちらも8ビット。
W4計測の終盤は別の学習処理と一部重なった可能性がある。

|モデル|最初の判定|完了|ONNX容量（MB）|
|---|---:|---:|---:|
|Small|10.6 / 18.8|21.3 / 43.5|211|
|440M ベース|22.3 / 53.7|41.6 / 116.7|454|
|440M hard INT8|22.8 / 53.1|41.8 / 106.7|454|
|440M hard W4|187.7 / 277.4|224.4 / 392.4|301|
|440M hard W4A8設定|41.9 / 103.6|57.3 / 162.6|301|
|440M repeat INT8|25.8 / 63.2|56.4 / 155.9|454|
|440M stop INT8|23.3 / 52.2|56.4 / 136.8|454|
|440M blend INT8|24.1 / 57.3|56.6 / 155.7|454|

## 再実行

`build/llm440` にモデル本体、config.json、tokenizer.json と id・sha を持つ info.json を配置する。
既存の一般文コーパス、業務評価データ、PyTorch、Transformers、ONNX 関連の依存ライブラリが必要。

```powershell
python -m scripts.export_llmjp_onnx build/llm440 build/eval440 --formats smooth
python -m scripts.train_business_440 --mode hard --output build/adapter440
python -m scripts.export_llmjp_onnx build/llm440 build/adapter440 build/hard440 --formats smooth w4 w4a8
python -m scripts.verify_llmjp_onnx build/llm440 build/adapter440 build/hard440 --formats smooth w4
foreach ($mode in 'repeat','stop') {
    python -m scripts.train_business_440 --mode $mode --output "build/adapter440$mode"
    python -m scripts.export_llmjp_onnx build/llm440 "build/adapter440$mode" "build/${mode}440" --formats smooth
}
python -m scripts.blend_business_440
python -m scripts.export_llmjp_onnx build/llm440 build/adapter440blend build/blend440 --formats smooth
python -m scripts.compare_business_decoding models/onnx-small/rinna.onnx build/eval440/smooth.onnx build/hard440/smooth.onnx build/hard440/w4.onnx build/hard440/w4a8.onnx build/repeat440/smooth.onnx build/stop440/smooth.onnx build/blend440/smooth.onnx --modes extend --report build/comparison440.json
python -m scripts.benchmark_business_repeat models/onnx-small/rinna.onnx build/business-K/smooth.onnx build/repeat440/smooth.onnx build/stop440/smooth.onnx build/blend440/smooth.onnx
python -m scripts.benchmark_business_preview build/eval440/smooth.onnx build/hard440/smooth.onnx build/repeat440/smooth.onnx build/stop440/smooth.onnx build/blend440/smooth.onnx
python -m scripts.prepare_business_onnx --source build/blend440 --dest models/onnx-business-440
python -m kana_rewriter.check_onnx config.onnx-business-440.toml
```
