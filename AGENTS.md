# 通常の開発時の読み方

現行版は README.md と変更対象のコード・テストから確認する。仕様の詳細は docs/README.md で該当資料を選ぶ。
旧版や学習実験を扱うときだけ experiments/、docs/legacy/、docs/history/、local-archive/ を参照する。モデル、ビルド出力、ログの一括読み込みは避ける。


# Google Colab CLI

このリポジトリの作業で Colab を指定されたら、Windows の PowerShell から WSL 上の公式 Colab CLI を呼び出す。このマシンでは Ubuntu の `yuuma` ユーザーに CLI を導入済み。認証には設定済みの Application Default Credentials（ADC）を使う。

```powershell
wsl.exe -d Ubuntu -- /home/yuuma/.local/bin/colab --auth=adc sessions
```

`Wsl/E_ACCESSDENIED` が出る場合は、サンドボックス外での WSL 実行が許可されていれば再試行する。認証が切れている場合は、ユーザーが PowerShell から再ログインする。認証コードは CLI のプロンプトに入力する。

```powershell
wsl.exe -d Ubuntu -- /home/yuuma/.local/opt/google-cloud-sdk/bin/gcloud auth application-default login --no-launch-browser --disable-quota-project --scopes=openid,https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/userinfo.email,https://www.googleapis.com/auth/colaboratory
```

## CPU ランタイムでの動作確認

以下はこの環境で実行済み。`2027` が返れば Python を実行できている。検証用セッションの作成に成功したら、コードの実行に失敗した場合もそのセッションを停止する。

```powershell
wsl.exe -d Ubuntu -- /home/yuuma/.local/bin/colab --auth=adc new -s kana-rewriter-cli-check
'print(2026 + 1)' | wsl.exe -d Ubuntu -- /home/yuuma/.local/bin/colab --auth=adc exec -s kana-rewriter-cli-check
wsl.exe -d Ubuntu -- /home/yuuma/.local/bin/colab --auth=adc stop -s kana-rewriter-cli-check
```

CPU を使う場合は `new` の既定値を使う。作業に GPU が必要な場合は `new` に `--gpu T4` などを指定する。`exec -f` にローカルファイルを渡す場合は WSL から読めるパスを使う。このリポジトリは `/mnt/c/workfile/kana-rewriter` にある。生成物が必要なら、セッションを止める前に `download -s <セッション名> <リモートパス> <ローカルパス>` で回収する。
