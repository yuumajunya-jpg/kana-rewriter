# Windows 版のセットアップ

業務文の続き予測を Qwen3.5-0.8B-Base の追加学習版（LoRA Rank 16）に変更しました。かな漢字変換は引き続き zenz です。どちらも ONNX Runtime で PC 内の CPU を使います。ベースモデル、追加学習した重み、トークナイザー、変換モデル、入力欄と連携する DLL はすべて同梱しています。

1. Windows 10/11 x64 に [Python 3.12（64 ビット）](https://www.python.org/downloads/windows/) をインストールします。端末で `py -3.12 -V` を確認してください。
2. 旧版を終了します。[リリース](https://github.com/yuumajunya-jpg/kana-rewriter/releases/tag/v0.1.0-tsf-direct.25) の Assets から **kana-rewriter-windows-x64-qwen-onnx-models.zip** をダウンロードし、右クリックの「すべて展開」で新しいフォルダーに展開します。Source code の ZIP にはモデルと DLL は入っていません。
3. 展開した kana-rewriter フォルダーで **setup-onnx.cmd** を実行します。初回は Python パッケージの導入にインターネット接続が必要です。モデルの追加取得はありません。変換と予測の例が表示され、Setup complete. と出れば準備完了です。
4. **start.cmd** で起動します。次回からはこの操作だけです。端末を開いたまま、メモ帳で日本語 IME をオンにして「いつもおせわに」と入力します。青い予測候補が出たら Alt+Enter で全体、Alt+J / K / L / セミコロンで先頭から1〜4ブロックを採用します。終了は端末で Ctrl+C です。

## 入力と予測の設定

この版では、通常の Enter で IME の入力を確定した後の自動変換がオンです。オフにするには、config.toml で `auto_replace_on_ime_commit = false` に変更して再起動してください。

確定済みの文章でも、対応する入力欄でカーソルを移動すると左側の文章から続きを予測します。句読点の直後も対象です。モデルが文章の終了を選んだ場合や次のトークンの確率が15%に満たない場合には、候補を表示しません。

続き予測では直前の24文字から始め、入力が続く間は最大32文字まで文脈を伸ばします。従来の範囲に戻すには `completion_adaptive_context = false` にしてください。入力更新時は直近4件の状態をメモリ内で再利用します。無効にするには completion_context_kv を false にします。

DLL の読み込みに失敗する場合は [Microsoft Visual C++ 再頒布可能パッケージ x64](https://aka.ms/vs/17/release/vc_redist.x64.exe) を導入し、再度セットアップしてください。モデルの出典と利用条件は MODEL_LICENSES.md と QWEN_LICENSE.txt を参照してください。
