# Windows 版のセットアップ

業務メール向けの続き予測に LiquidAI LFM2.5-1.2B-JP-202606 Q4_K_M と追加学習済み LoRA を使用します。かな漢字変換は従来の zenz ONNX です。GPU は不要です。

1. Windows 10/11 x64 に [Python 3.12（64ビット）](https://www.python.org/downloads/windows/) をインストールします。端末で `py -3.12 -V` を確認してください。
2. [リリース](https://github.com/yuumajunya-jpg/kana-rewriter/releases/latest)の Assets から **kana-rewriter-windows-x64-lfm.zip** を取得し、右クリックの「すべて展開」で新しいフォルダーに展開します。旧版は終了しておきます。
3. 同梱の MODEL_LICENSES.md と LIQUID_LICENSE.txt を確認してください。業務利用には Liquid の商用利用条件があります。[公式ライセンス](https://huggingface.co/LiquidAI/LFM2.5-1.2B-JP-202606/blob/main/LICENSE)の第5条と売上高の条件をご確認ください。
4. 展開先の kana-rewriter フォルダーで **setup-lfm.cmd** を実行します。初回はインターネット接続が必要です。専用の仮想環境に依存パッケージを導入し、公式のベースモデル約731 MBを取得して SHA-256 を検証します。変換と予測の例が表示され、Setup complete. と出れば成功です。通信が切れた場合は再実行してください。
5. **start.cmd** で起動します。次回からはこの操作だけです。端末を開いたまま、メモ帳で日本語 IME をオンにして「いつもおせわに」と入力します。青い予測候補が出たら Alt+Enter で全体、Alt+J / K / L / セミコロンで先頭から1〜4ブロックを採用します。終了は端末で Ctrl+C です。

推論はローカルで行います。入力更新時には直近4件の入力状態をメモリ内で再利用します。無効にするには config.toml の completion_context_kv を false に変更し、再起動します。通常の Enter による確定後の自動置換は旧配布版と同様にオフです。必要なら auto_replace_on_ime_commit を true に変更します。

DLL の読み込みに失敗する場合は [Microsoft Visual C++ 再頒布可能パッケージ x64](https://aka.ms/vs/17/release/vc_redist.x64.exe) を導入して再度セットアップしてください。
