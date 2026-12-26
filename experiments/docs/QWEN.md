# Qwen3.5-2B-Base での業務文補完

## モデルと利用条件

- [Qwen3.5-2B-Base](https://huggingface.co/Qwen/Qwen3.5-2B-Base/tree/b1485b2fa6dfa1287294f269f5fb618e03d52d7c) を使用。約20億パラメータ、2026年3月公開。[公式の Apache License 2.0](https://huggingface.co/Qwen/Qwen3.5-2B-Base/blob/main/LICENSE) に売上高制限はない。ベースや派生物の再配布時はライセンスや帰属表示等を確認する。
- [Windows評価用Q4_K_M](https://huggingface.co/mradermacher/Qwen3.5-2B-Base-GGUF/tree/85875686059c8887714b9cfbe4f091efc5484a2d) は第三者による量子化。1,274,396,800バイト。models/qwen35-base.gguf の SHA-256 は 1c42c644e4018f02ddf736e08426aa4597ba76f9de2aa649ef4cd669231743d3。
- 学習はQwenの重みから開始し、Liquidの重みも出力も学習には使っていない。変換用zenzのライセンスは従来どおり別に適用される。
- ベースと 9,447,168 バイトの LoRA を別々にロードする。定型句、複数候補の選別、辞書の補助はオフ。変換設定は config.lfm.toml と同じ。

## 手順とデータ

[PFN Japanese Mail Bench](https://huggingface.co/datasets/pfnet/japanese-mail-bench) の合成メールを400通、50通、50通に分けた。学習用の文と自作の合成テンプレートを混ぜて16,384例をサンプリングした。重複があるため文の種類数とは異なる。開発・最終評価の全文と同じ学習例は除外した。文末の定型句には共通部分がある。

1. python -m scripts.build_qwen で学習コードを生成。Colab T4 の同一カーネルで scripts/qwen_load.py、build/qtrain.py、scripts/qwen_select.py の順に実行する。transformers 5.24.1 を使用した。
2. 24層の MLP の gate、up、down にランク8、alpha 16 の LoRA を追加。カーソル前後を個別にトークン化し、直後の最大9トークンを学習。先頭トークンの損失は2倍。AdamW、バッチ32、学習率は最初の256更新が0.00008、残りが0.00004。
3. 開発用99文396地点、正解3,538字で選定。128、256、384、512更新は順に1,127、1,201、1,220、1,207字。LoRA の A、B それぞれを平均した後半3時点は1,241字、全4時点は1,211字。後半3時点を qbest.npz に保存。
4. tune(tok,net,mail_only=True) を実行し、上記平均版から学習用メールだけで学習率0.00002で継続。64、128、192更新の開発用は1,268、1,255、1,256字。64更新（追加2,048例）の qmail64.npz を採用候補とした。開発用はGPUでの候補選択の近似値。
5. 回収した重みを python -m scripts.export_mail_adapter models/qbest.npz models/qwen35-mail.gguf --arch qwen35 で変換。仕上げ版は qmail64.npz と qwen35-finish.gguf に置き換える。
6. Windows 上で python -m scripts.eval_june config.qwen-finish.toml --sets new local pfn を実行。python -m scripts.report_qwen config.qwen-finish で集計する。平均版は config.qwen を使う。連続入力の計測は python -m scripts.qwen_speed config.qwen-finish.toml で行う。

## 判定方法

正解と先頭から一致して1回の候補選択で採用できる最大文字数を各地点で合計する。入力地点ごとに正解区間は重複する。開発用で選定したモデルを既存のテストで比較したもので、実利用者の採用率や節約打鍵数は測定していない。

## Windowsでの実測

| 評価対象 | 地点数 | 正解文字数 | LFM 6月平均版 | Qwen平均版 | Qwen仕上げ版 |
|---|---:|---:|---:|---:|---:|
| 新規40文 | 160 | 1,283 | 382 | 374 | 399 |
| 既存36文 | 216 | 2,220 | 448 | 438 | 433 |
| PFN 50通 | 400 | 3,738 | 1,335 | 1,354 | 1,348 |
| 合計 | 776 | 7,241 | 2,165 | 2,166 | 2,180 |
| うち本文途中 | 212 | 3,853 | 303 | 249 | 237 |
| うち文末付近 | 564 | 3,388 | 1,862 | 1,917 | 1,943 |

残り全文が一致した地点数は順に350、375、376。1字以上採用できた地点数は550、541、545。仕上げ版は文末で81字増え、途中で66字減った。LFMは保存済みの6月平均版の実測値で、入力更新間の状態再利用を導入する前のもの。Qwenは再利用有効で測定した。

3群それぞれで文またはメール単位に復元抽出して合計差を求めた。1万回、乱数シード604で仕上げ版とLFMの差の95%ブートストラップ区間は−131〜+168字。差は小さく、未知の文章での優越性も統計的な同等性も示していない。

この作業環境では start-qwen-finish.cmd で仕上げ版、start-qwen.cmd で平均版を起動する。--check を付けると入力欄を操作せず予測だけを試せる。モデルと依存パッケージはローカルに配置済み。公開中のWindows版は変更していない。

## 連続入力

Core i7-1065G7、4スレッド、単独実行。8文を1文字ずつ伸ばした各8地点。モデル起動と描画を除き最初の候補ブロックまたは空応答までの中央値を測定した。

| モデル | 初回8地点（再利用有効） | 追加入力56地点（無効） | 追加入力56地点（有効） | 有効・無効で出力一致 |
|---|---:|---:|---:|---:|
| LFM | 210.6 ms | 241.8 ms | 45.1 ms | 64/64 |
| Qwen仕上げ版 | 330.1 ms | 377.3 ms | 100.9 ms | 62/64 |

Qwenは2地点で予測文が変わり、その2地点の選択可能文字数はいずれも1字のまま。64地点の正解416字に対してLFMは171字、Qwenは139字。これは新規40文中8文を別の入力位置でも測った部分集合で、776地点の合計には加えていない。

## ONNX Runtime CPU 試験

同じ仕上げ版、Windows Core i7-1065G7、各4スレッド。8文の末尾10字前から3字前まで、各8地点を順番に入力した。初回8件、追加入力56件。ウォームアップ後、候補の最初のブロックが出るまで、または空応答までを比較。UIやロード時間は含めない。両者とも直近4入力の状態を保存する。

| 項目 | llama.cpp | ONNX Runtime 1.32.0 CPU |
|---|---:|---:|
| 初回中央値 | 326.2 ms | 243.1 ms |
| 追加入力中央値（再利用なし） | 351.5 ms | 268.2 ms |
| 追加入力中央値（再利用あり） | 103.6 ms | 75.1 ms |
| 追加入力90パーセンタイル（再利用あり） | 307.4 ms | 219.0 ms |

再利用ありで56回中54回はONNXのほうが速かった。全64地点で候補が同じものは44件。一致した候補だけで追加入力を比較しても102.8 msから75.2 msになった。選択可能文字数は416字中139字と140字。再利用有無でONNXの出力は3地点変化した。

試作版は元のGGUFから行列を復号し、MatMulNBits（4ビット、32要素単位、accuracy_level=4）に再量子化。LoRAは別の行列演算として適用。入力埋め込みとトークナイザーは元のGGUFを使用するため、試作の実行にはGGUFも必要。推論エンジン以外の差も含む。既定の予測処理と配布版には未反映。

再現には作業環境の PYTHONPATH に models/completion-eval/deps と build/onnx-eval-deps を指定し、以下を順に実行する。中間生成物は build/qwen-ort に置く。

~~~powershell
.venv/Scripts/python.exe -m scripts.qwen_ort_pack
.venv/Scripts/python.exe -m scripts.qwen_ort_export
.venv/Scripts/python.exe -m scripts.qwen_ort_bench
.venv/Scripts/python.exe -m scripts.qwen_speed config.qwen-finish.toml
.venv/Scripts/python.exe -m scripts.qwen_ort_report
~~~
