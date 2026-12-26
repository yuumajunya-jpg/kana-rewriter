# 過去の学習・評価実験

現行版の利用には不要です。実験時のファイル名とモジュール名を残しています。

- [業務混合版の学習と比較](docs/MINICPM_BUSINESS.md)
- [メール追加実験](docs/MINICPM_MAILPLUS.md)
- [学習計画](docs/COMPLETION_TRAINING_PLAN.md)
- scripts はデータ作成、学習、変換、測定用のコードと素材、tests は当時の評価データとテストです。
- launchers は旧設定と起動ファイル、native は Qwen 用の実験実装です。

当時のコマンドは元のディレクトリ配置を前提としています。この作業環境ではリポジトリ直下で次のコマンドを実行すると復元対象を確認できます。

    .venv\Scripts\python.exe -X utf8 local-archive/cleanup/restore.py --group experiments

末尾に --apply を付けると、既存ファイルを上書きせず元の位置へ移動します。起動ファイルは別グループ experiments/launchers です。モデルや中間生成物の復元は local-archive/README.md を参照してください。削除済みの外部モデルや生成物は別途取得・再作成が必要です。
