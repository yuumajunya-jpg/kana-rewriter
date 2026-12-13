# Windows で ONNX 版を使う

**初めて使う PC では、[リリース一覧](https://github.com/yuumajunya-jpg/kana-rewriter/releases)から `kana-rewriter-windows-x64-onnx-models.zip` を選びます。**
この ZIP には、かな漢字変換用の zenz、続き予測用の rinna、入力欄と連携する DLL が入っています。
両モデルとも CPU で動きます。
Python 本体と依存パッケージは含みません。

## 初回の準備

1. Windows 10/11 の x64 PC に [Python 3.12（64 ビット）](https://www.python.org/downloads/windows/) をインストールします。
   すでに入っていれば、端末で `py -3.12 -V` または `python -V` を実行してバージョンを確認します。
2. ZIP を右クリックして「すべて展開」を選びます。
   更新時も、新しいフォルダーに展開してください。
3. 展開した `kana-rewriter` フォルダーで **setup-onnx.cmd** をダブルクリックします。
   初回はインターネット接続が必要です。
   スクリプトはフォルダー内に `.venv` を作り、ONNX Runtime などをインストールして、両モデルで例文を処理します。
4. **start.cmd** をダブルクリックします。
   2 回目以降はこの操作だけで起動できます。
   起動中は端末を開いたままにします。
   終了するときは端末で Ctrl+C を押します。

PowerShell から実行すると、セットアップの結果を読み返せます。

```powershell
.\setup-onnx.cmd
.\start.cmd
```

確認時には `zenz: 散歩 / rinna: ...` のように変換結果と続きが表示され、最後に `Setup complete.` と表示されます。
モデルの推論は PC 内で完結します。
GPU、CUDA、PyTorch、Transformers、llama.cpp、C++ ビルド環境の追加インストールは不要です。

## メモ帳で試す

日本語 IME をオンにして「きょうはいいてんき」と入力します。
変換プレビューの後ろに青い文字で続きが出たら、Alt+Enter で表示中の候補全体を確定できます。
Alt+J、Alt+K、Alt+L、Alt+; では、先頭からそれぞれ 1、2、3、4 ブロック分の続きを取り込みます。
予測が表示されない場合もあります。

配布版では、通常の Enter で確定した本文の自動置換をオフにしています。
有効にするには `config.toml` の `auto_replace_on_ime_commit` を `true` に変更し、再起動します。
手動変換には Ctrl+Enter、選択範囲の変換には Ctrl+Shift+Enter を使います。

## 文脈の長さを変更する

既定値は 32 文字です。
zenz は前後それぞれ最大 32 文字、rinna は左側の最大 32 文字と変換候補を使います。
両方とも、入力中の読みや変換候補を除いた文脈の計算結果（KV キャッシュ）を再利用します。

今回だけ 16 文字で試すには、起動中のアプリを終了し、次を実行します。

```powershell
.\start.cmd --context-chars 16
```

毎回変更するには `config.toml` の `context_chars = 32` を編集します。
設定を引き継ぐ場合は、新しい設定ファイルに必要な項目だけを転記してください。

## モデルなし版で更新する

`kana-rewriter-windows-x64-onnx.zip` にはモデルがありません。
同じ形式の同梱版から `models` フォルダーをコピーして、次の配置を確認してからセットアップしてください。
GGUF ファイルはこの設定では使えません。

```text
kana-rewriter/
  config.toml
  setup-onnx.cmd
  start.cmd
  models/onnx/
    zenz.onnx
    rinna.onnx
    rinna-tokenizer.json
```

## 起動できないとき

- `py` と `python` がどちらも見つからないときは、Python 3.12 x64 を PATH に追加し、端末を開き直します。
- ONNX Runtime の読み込みで DLL エラーが出たら、[Microsoft Visual C++ 再頒布可能パッケージ（x64）](https://aka.ms/vs/17/release/vc_redist.x64.exe)を導入して、セットアップを再実行します。
- `KANA_REWRITER_PYTHON` を設定している場合、起動時にはその Python を優先します。配布版の仮想環境を使うには、この変数を解除します。
- 入力欄で候補が出ないときは、アプリを終了し、次のコマンドで入力欄を操作せずに両モデルの推論を確認できます。

```powershell
.\.venv\Scripts\python.exe -m kana_rewriter.check_onnx config.toml
```

モデルの出典とライセンスは ZIP 内の `MODEL_LICENSES.md` を参照してください。
