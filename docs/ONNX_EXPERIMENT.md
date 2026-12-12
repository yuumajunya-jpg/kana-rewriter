# zenzとrinnaのCPU推論比較

このPCではAVX2とFMAを有効にしたllama.cppと、ONNX RuntimeのCPU版を使用した。数値はこの環境の実測で、CPU、負荷、実行環境によって変わる。各表は同じ試験内で比較する。画面描画、IME通知待ち、モデルの初回ロードは含まない。

## かな漢字変換と続き予測の合計

前文を加えた55例を各方式で交互に処理した。左文脈は最大16文字、CPUは各1スレッド、続き予測は同じrinna ONNX INT8。変換を開始してから最初の予測ブロックを得るまでの中央値を示す。

| 条件 | 比較対象 | zenz GGUF Q5_K_M | zenz ONNX INT8 |
|---|---:|---:|---:|
| 別の文脈での初回変換 | 55例 | 50.3 ms | 20.1 ms |
| 同じ文脈で読みを1文字追加 | 両方で予測が出た51例 | 29.5 ms | 23.2 ms |

初回の読みは完成直前まで入力した文字列。次の入力ではGGUF側が既存の共通部分を利用できる。ONNX版は入力をまたいでKVキャッシュを再利用しない。

## zenzの出力確認

- 文末と文中の各55例で、途中と完成時の計220入力すべてでGGUF版と入力トークンが一致した。完成時の110例では、チャネル別INT8版とGGUF版は全件同じ出力で、参照表記と一致したのは103例だった。
- 元の重みをFP32で実行したPyTorchとONNXの比較では55例すべてで出力が一致した。
- 別の620入力ではチャネル別INT8版とGGUF版の結果が32件異なった。異なる結果がすべて誤りとは限らない。制御文字を含む出力が両方式で見つかったため、比較後にU+EE08を含む結果も拒否するよう変更した。
- CPU設定の別試験では128入力でGGUFのバッチサイズを512から128にすると中央値は46.7から43.1 msになった。Kキャッシュの8ビット化では2件の出力差が出た。ONNXの1、2、4スレッドはそれぞれ23.8、19.2、18.7 msだった。複数セッションを同時に保持した測定であり、標準設定は変更していない。別ビルドやGPUは未比較。

## rinnaの直接比較

メールやチャットなどの234例に前文を加え、左文脈16文字と変換候補を入力した。元の同じ重みから作った各形式に、同じ外部トークナイザーでIDを渡した。入力ごとに履歴をリセットし、最大8トークン、12文字、句読点で終了。最初のブロックの中央値は候補が出た例に限る。正解文字数は参照する続きと先頭から連続して一致した文字数の合計。

| エンジン | 最初のブロック | 生成完了 | 候補あり | 正解文字数 |
|---|---:|---:|---:|---:|
| llama.cpp FP32 | 27.73 ms | 50.73 ms | 233 | 274 |
| ONNX Runtime FP32 | 12.69 ms | 32.28 ms | 233 | 274 |
| llama.cpp Q8_0 | 17.96 ms | 27.63 ms | 233 | 282 |
| ONNX Runtime INT8 | 5.11 ms | 10.92 ms | 227 | 203 |
| PyTorch INT8 | 12.47 ms | 35.36 ms | 230 | 175 |

FP32同士は候補なしを含め全234例で一致した。Q8_0と動的INT8の両方で候補が出た227例の中央値は18.27 msと5.11 ms。量子化方式が異なるため、差にはエンジン以外の影響も含む。

入力間のKV再利用を別途試すと、ONNX INT8の初回予測は8.0から4.6 msに短縮した。ただし、直前の入力が末尾1文字を除く文だった場合と、そこに「あつい」を加えてから修正した場合で32件の予測が変化した。試用版では生成中だけKVを保持する。

トークン化と累積デコードだけの試験では、234例と境界条件10例でTransformers経由が0.109 ms、内部トークナイザー直接呼び出しが0.055 ms。直接SentencePieceを使うと7件で入力IDが変わった。生成部分だけを単独で復号する方法では空白の扱いなどに差が出た。短縮幅が小さいため従来の処理を維持した。

## zenzの試用手順

[Miwa-Keita/zenz-v3.2-xsmall](https://huggingface.co/Miwa-Keita/zenz-v3.2-xsmall/tree/a5985b590c984e71d7d6088551aaec557508d4d2) のBF16重みをFP32に展開し、さらにチャネル別INT8に変換した。元モデルの表示ライセンスは[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。生成物はローカルの検証用で、リポジトリには含めていない。

変換にはonnx、onnxruntime、safetensors、numpy、ml_dtypes、tokenizersを使用する。実行にはonnxruntime、numpy、tokenizersが必要。リポジトリのルートで実行する。

```powershell
hf download Miwa-Keita/zenz-v3.2-xsmall --revision a5985b590c984e71d7d6088551aaec557508d4d2 --local-dir models/zenz-v3.2-xsmall-original
python scripts/export_rinna_onnx.py --zenz models/zenz-v3.2-xsmall-original
python -m kana_rewriter --config config.toml --zenz-onnx build/zenz_eval_pc.onnx --context-chars 16 --text はいしゃ --left-context 歯が痛いので、 --right-context に行く
```

FP32は `build/zenz_eval_fp.onnx` を指定する。このエクスポーターが埋め込んだ語彙の終端IDを使う。モデル設定内のIDと語彙内の `</s>` のIDが異なるため、設定値だけで停止を判定しない。
