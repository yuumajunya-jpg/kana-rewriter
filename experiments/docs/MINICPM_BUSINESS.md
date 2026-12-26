# 業務向け MiniCPM5 の試作

2026 年 12 月 18 日。メール、業務チャット、報告・議事録、手続案内、技術文書の続きを 1 件提案するモデルを比較した。
この作業環境では try-mini-office.cmd で混合版を試せる。文章を 1 行入力して Enter を押し、空行で終了する。
この作業環境の常駐版は [start-mini-office.cmd](../../start-mini-office.cmd) から起動する。配布版や従来の起動ファイルは変更していない。

## Windows 常駐版

[設定](../../config.mini-office.toml)で zenz ONNX と MiniCPM5 日本語 Q4、専用 tokenizer.json、mini-office.gguf を指定する。既存の仮想環境、models/completion-eval/deps、TSF DLL が必要。モデルファイルは Git 管理外。

入力欄からカーソル左の最大128文字を取得する。長文では末尾64文字から予測し、同じ欄への追加入力では文頭を維持して最大128文字まで伸ばす。次の追加で範囲を超えると末尾64文字から再開する。短い入力はそのまま使う。入力欄の切り替えや編集で前回の範囲を維持できない場合も選び直す。

前回と一致する先頭トークンの計算を再利用し、入力の更新時に古い生成をキャンセルする。計算できた候補から順次表示し、句読点、24トークン、24文字のいずれかに達したら終了する。推論が遅いと最初の表示も遅くなる。

従来のWindows向け2秒計測で混合版の先頭一致文字数は社内24、社外27、freee 12。今回追加計測した科研費30問では49文字、正解全文が入力に含まれる1問を除くと17文字。メール40問と科研費29問の計69問では混合版68、学習前35、667例版53、1万例の途中版41文字。既存の測定値と同じ条件で集計した。2秒計測は最後の2トークン以外を処理済みとし、常駐版の待ち時間や表示文字数制限を含まない。

## 文字数上限での切り替え時間

[測定コード](../../scripts/office_rollover.py) は Windows CPU 4スレッドで、混合版を読み込んでウォームアップした後、既存の6文章（句点・読点・文中を各2例）を各設定で1回ずつ測る。各欄は最初の表示可能なブロックを生成するまでの中央値。画面描画、モデル読み込み、入力監視の時間は含まない。生データは build/office-rollover.jsonl。

|開始〜上限|長文を初めて処理|上限に達する1文字|文頭を切り替える次の1文字|その次の1文字|
|---|---:|---:|---:|---:|
|64〜128字|1.14秒|103 ms|1.14秒|120 ms|
|128〜256字|2.14秒|97 ms|2.06秒|96 ms|
|256〜512字|3.79秒|99 ms|3.80秒|98 ms|

上限の1文字手前で入力を処理してから、1文字ずつ追加。文頭の切り替えは通常の追加入力と区別する。以前の約97 msは256字から258字まで伸ばす途中の測定。各設定の予測精度はこの試験では比較していない。

## データと条件

全モデルは MiniCPM5-2B-ja-cpt-v1 の業務文向け [mini-scale](PAUSE_COMPLETION.md) から出発した。
既存版はすでに合成データで学習している。「公開文書版」は今回追加するデータの範囲を示す。
個人のメール、入力履歴、Teams や Slack の実ログは使っていない。

| 出典 | 公開文書版 | 混合版 |
|---|---:|---:|
| 官公庁の FAQ | 1,600 | 320 |
| freee の技術文書 | 448 | 304 |
| PFN の合成メール | 0 | 社内 280、社外 280 |
| 自作の合成チャット | 0 | 352 |
| 自作の報告・議事録・企画文 | 0 | 160 |
| NVIDIA の合成業務文書 | 0 | 352 |

合成チャットと報告文は定型句を組み合わせて生成した。対照的に、官公庁や企業の公開文書については公開元の本文を使った。各文の執筆過程は確認していない。
NVIDIA の文書は問い合わせ記録やインシデント報告など 4 種から抽出し、注釈範囲と重なる文、数字や英字を含む文を除外した。

両版とも MLP 全 42 層、Rank 8、alpha 16 で 2,048 例を 128 更新した。
入力末尾 128 文字から、続きの最大 20 トークンを学習した。先頭トークンの損失を 4 倍にした。
32 更新ごとに開発用 6 分野の平均損失を分野ごとに求め、その合計が最小だった重みを選んだ。どちらも 128 更新目だった。

## 評価

各 20 地点。GPU では FP16 に LoRA を合成し、Greedy、最大 24 トークン、時間制限なしで生成した。
数値は句点または改行までの正解と候補が先頭から一致した文字数の合計である。採用率は測定していない。

| 分野 | 既存版 | 公開文書版 | 混合版 |
|---|---:|---:|---:|
| 社内メール | 13 | 3 | 25 |
| 社外メール | 9 | 7 | 31 |
| 手続案内 | 9 | 26 | 14 |
| 技術文書 | 16 | 11 | 12 |
| 業務チャット | 1 | 4 | 2 |
| 報告・議事録 | 4 | 5 | 4 |
| 合計 | 52 | 56 | 88 |

混合版は既存版より 9 地点で増加、5 地点で減少、106 地点で同点だった。
合計の増加 36 字のうち 34 字はメールによる。6 字以上一致した地点は 3 件から 6 件になった。
官公庁 FAQ は機関、技術文書はファイル、メールは従来のメール単位で分割した。同じ配布元の表現が複数の分割に含まれる可能性がある。
チャットと報告のテストは [独立に用意した自作例](../tests/office_holdout.txt) である。実務での有用性や未知の企業での性能には追加の検証が必要となる。

## 出典と加工

- [JaGovFaqs-22k](https://huggingface.co/datasets/matsuxr/JaGovFaqs-22k/tree/a9fd35ae0f7d984cef7c054cfa6ae68bc7b5d354) は各官公庁の FAQ を matsuxr が収集したデータ。回答から文を抽出して分割した。抽出候補の権利者名と URL は build/biz-sources.tsv に出力する。
- [freee アクセシビリティー・ガイドライン](https://github.com/freee/a11y-guidelines/tree/bc24ea044958a6c658c8e0d1f376079bb069703d) はフリー株式会社が作成。日本語の rst ファイルから本文を抽出して分割した。
- [NVIDIA Nemotron-PII-Japan](https://huggingface.co/datasets/nvidia/Nemotron-PII-Japan/tree/a074898c902870f2830b521cfac8a1482515374f) は NVIDIA が作成。上記の条件で抽出、分割した。
- 以上 3 件の配布元の表示は [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。第三者の権利や個別の例外を含む配布可否は本試験で確認していない。外部配布時には出典一覧、変更表示とライセンスの扱いを確認する。
- [Japanese Mail Bench](https://huggingface.co/datasets/pfnet/japanese-mail-bench) は Preferred Networks の合成メール（Apache 2.0）。社員が送信するシナリオから抽出した。分割は scripts/june_data.py に従った。

## 再現

1. 上記の固定版の FAQ の data.jsonl を build/gov-faq.jsonl に、freee の GitHub ソース ZIP を build/freee-a11y.zip に置く。既存の models/pfnet-mail.jsonl を使う。
2. python -m scripts.biz_prepare、python -m scripts.build_biz の順に実行する。build/biz.json と models/mini-scale.npz を Colab の /content に同名で置く。
3. T4 の同じカーネルで scripts/mini_load.py、scripts/biz_load_data.py、scripts/biz_corpus.py、build/bizfit.py、build/bizeval.py の順に実行する。mini-public.npz と mini-office.npz を models に、biz-results.json を build に回収する。
4. 以下で集計・変換する。外部配布用のパッケージは作成しない。

~~~powershell
.venv/Scripts/python.exe -m scripts.biz_report
foreach ($name in 'mini-public','mini-office') {
    .venv/Scripts/python.exe -m scripts.export_mail_adapter "models/$name.npz" "models/$name.gguf" --arch llama
}
$env:PYTHONPATH = 'models/completion-eval/deps'
.venv/Scripts/python.exe -X utf8 -m scripts.biz_cpu
~~~

## Windows での 2 秒以内の結果

同じ 120 地点を Q4_K_M と個別の LoRA、CPU 4 スレッド、Greedy で比較した。
末尾 2 トークン以外の入力処理を済ませてから 2 秒以内に生成された文字を数えた。
文章の取得、画面表示、入力停止の検出は含まない。各 1 回の測定である。

| 分野 | 既存版 | 混合版 |
|---|---:|---:|
| 社内メール | 7 | 24 |
| 社外メール | 8 | 27 |
| 手続案内 | 9 | 14 |
| 技術文書 | 16 | 12 |
| 業務チャット | 2 | 2 |
| 報告・議事録 | 4 | 3 |
| 合計 | 46 | 82 |

1 文字以上一致した地点は 15 から 17、6 文字以上は 2 から 6 に増えた。
メール以外の 80 地点の合計はどちらも 31 文字だった。
起動例で「前の会議が長引いているので、」に「少し時間が空いています。」と続ける誤りもあった。

