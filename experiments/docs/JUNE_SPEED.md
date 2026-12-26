# 6月平均版の連続入力試験

Core i7-1065G7、CPU 4スレッド。新規40文の先頭から5文おきに8文を選び、残り10文字から3文字まで1文字ずつ入力した。計64地点、正解416字。初回は各文の最初の入力であり、モデル起動は含まない。画面描画、IME、入力中断も含まない。

|条件|初回中央値 ms|追加入力中央値 ms|追加入力90パーセンタイル ms|選択可能文字数|前回版と同じ候補数|
|---|---:|---:|---:|---:|---:|
|前回版|219.0|221.9|298.9|171|64|
|入力末尾の状態を保存|242.6|53.9|138.8|171|64|
|末尾2トークン手前で分割|270.2|117.7|137.1|168|59|
|統合|231.3|263.1|427.2|66|18|
|統合と末尾保存|294.7|56.1|150.3|63|18|

最初の候補ブロックまたは空応答まで。直近4件の入力直後の系列状態を保存し、トークン列が新入力の厳密な接頭辞なら復元した。末尾保存で56回中50回ヒット。最大447,168バイト/件。2トークン手前で分割すると56回ヒットしたが出力差があった。測定は各条件1巡で、一部でモデル変換が並行した。小さな速度差は解釈しない。

統合は既存GGUFの48個のMLP重みを復号し、LoRA差分を加え元の各テンソル型で再量子化した。未量子化の原本からの統合は未評価。

## 別計測

状態再利用なしで64地点の先頭トークンのargmaxまでを計測。前回版254.6 ms、統合版236.8 ms、ONNX Runtime 1.32.0 CPU版444.6 ms。前回版との先頭一致は統合28件、ONNX 25件。ONNXは統合版と50件一致。統合版からMatMulNBits 4ビットへ再変換した試作で、入力埋め込みは外部FP32。数値等価性は未確立。エンジン単体の比較や連続デコードの評価には使えない。

## 再実行

リポジトリ直下のPowerShellで実行する。実験専用で通常起動には影響しない。

~~~powershell
$env:PYTHONPATH="models/completion-eval/deps;build/onnx-eval-deps"
$env:OPENBLAS_NUM_THREADS=2
.venv/Scripts/python.exe -m scripts.fuse_june
.venv/Scripts/python.exe -m scripts.speed_june base reuse lag-reuse fused fused-reuse
.venv/Scripts/python.exe -m scripts.june_ort
.venv/Scripts/python.exe -m scripts.june_first
~~~

出力は build/speed-*.json と build/june-first.json に保存する。
