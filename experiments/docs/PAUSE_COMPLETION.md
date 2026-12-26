# 入力が途切れたときの日本語補完

2026 年 12 月 17 日時点の設計案。
Windows のローカル CPU で動かし、かな漢字変換と通常の Enter 操作は維持する。
入力中に直前の段落を読み込んでおき、利用者が手を止めたときに、続く一節を 1 件だけ表示する。

たとえば、前の文に「見積書の送付期限は金曜です。」とあり、「お手数ですが、」で止まったとする。
「金曜までに見積書をお送りください。」が候補の一例になる。
期限を月曜に変えた場合や、期限を削った場合も試し、前の文に応じて補完が変わるかを確認する。

## 最初に比較するモデル

配布版の Qwen3.5-0.8B と同じ入力を使う。
本文をそのまま渡せる事前学習モデルを優先し、初回は追加学習を行わない。

| モデル | 比較の目的 |
|---|---|
| [MiniCPM5-2B-ja-cpt-v1](https://huggingface.co/nazunaex/MiniCPM5-2B-ja-cpt-v1/blob/main/README_ja.md) | 日本語補完の第一候補。日本語を中心に約 5 億トークンを継続学習した実験モデル。作者の JCommonsenseQA 評価では元モデルの 52.90% から 57.46% に改善した。補完精度と Windows での量子化推論は未確認。 |
| [Qwen3.5-2B-Base](https://huggingface.co/Qwen/Qwen3.5-2B-Base) | 手元で動く比較基準。既存の短文用 LoRA の有無も比較する。 |
| [LFM3-1.7B-Base](https://huggingface.co/LiquidAI/LFM3-1.7B-Base) | 速度を重視した候補。日本語を含む 16 言語に対応。[メーカーの速度評価](https://www.liquid.ai/blog/lfm3)は別環境の調整済みモデルによる。配布前に独自ライセンスを確認する。 |
| [Qwen3.5-4B-Base](https://huggingface.co/Qwen/Qwen3.5-4B-Base) | 2B から規模を上げたとき、前文の条件を反映できる割合と待ち時間がどう変わるかを測る。 |

[Gemma 4 E2B](https://huggingface.co/google/gemma-4-E2B) は実効 2.3B、埋め込み込みで 5.1B なので、メモリ使用量を測れる段階で比較に加える。
[Qwen4-35B-A3B](https://huggingface.co/blog/qwen4) は埋め込みを含めて約 56B あり、今回の常駐モデルの候補から外す。

## 手元の予備計測

Core i7-1065G7、4 スレッド、llama-cpp-python 0.3.36 で、手元の Qwen3.5-2B-Base Q4_K_M を LoRA なしで実行した。
ウォームアップ後に自作の 5 例（入力 10〜26 トークン）を各 1 回測った。
各例で PromptStates に末尾 2 トークンを除く状態を保存し、復元開始から貪欲法で各トークンを選ぶまでを計測した。
モデルのロード、先に済ませた文脈処理、画面表示は含まない。

| 生成済みトークン数 | 最短 | 中央値 | 最長 |
|---|---:|---:|---:|
| 1 | 130 ms | 150 ms | 219 ms |
| 8 | 737 ms | 877 ms | 2,315 ms |
| 24 | 2,229 ms | 2,606 ms | 8,946 ms |

24 トークンは 24 文字とは限らない。
生成を途中で打ち切らずに測ったため、改行や反復も含む。
「今週は出張でオフィスに戻れないため、」には休憩時間の話が続いた。
少数例で時間のばらつきも大きく、この結果だけでは長い文脈での実用性を判断できない。

## 入力と表示

1. 入力のたびに最新のカーソル位置と本文を記録する。
   変換を優先し、補完側は古い要求を破棄する。
   文脈は直近 256 字から始め、入力が続く間は開始位置を固定して共通部分の計算結果を再利用する。
   生成した未採用の候補は本文に含めない。
2. 読点・句点の直後はすぐ生成を始め、その他の位置では最後の入力から 200 ms 待つ。
   入力が再開したら表示を消し、生成を中止する。
   入力欄、カーソル、本文、変換状態が変わった場合も同様に扱う。
3. 最初の試作では 12〜32 字を目安に、句点か改行で終了する。
   読点では続行できるようにする。
   一括表示と、8 字以上で意味が通る区切りに達したらそこまで先に表示する方式を比較する。
   先に表示した部分と採用キーの対応は固定する。
   採用直前に入力先を再確認する。
4. 直前の文の反復や、文脈にない日付・金額を含む候補は表示を控える。
   事実を決められない入力では、短く切り上げるか何も表示しない。

現行の [PromptWindow](../../kana_rewriter/completion.py) は配布設定で 24〜32 字に絞り、同ファイルの blocks は読点でも終了する。
[設定](../../kana_rewriter/core.py) の出力上限は既定 16 字、最大 24 字で、[GGUF 版](../../kana_rewriter/gguf_completion.py) にも入力 240 トークン、生成 16 トークンの制限がある。
試作ではこれらを合わせて変更し、[プレビュー](../../kana_rewriter/preview.py) の 0.5 秒の鮮度確認は維持する。
生成中も同じ入力先の状態を再取得し、確認が途切れたら候補を破棄する。

## 採用の判断

[従来の評価](QWEN.md) は 776 地点のうち 564 地点が文末付近だった。
今回は業務メール、チャット、説明文から、読点後・句点後・句読点のない区切りを各 50 地点ずつ用意する。
同じ文書の別の位置や言い換えは同じグループに置き、学習用と評価用に分ける。

まず現行モデルでも 32 字と 256 字の入力を比較して、文脈を広げる効果を測る。
各候補を同じ条件で動かし、最後の打鍵から 1 秒、2 秒、3 秒で再入力した場合に、表示済みでそのまま使える文字数を集計する。
間に合わなかった地点と非表示の地点は 0 字とする。
正解との先頭一致に加え、モデル名を伏せて別表現も人が判定する。
前文の条件を変えた対照例での矛盾率、初回表示時間の中央値と 90 パーセンタイル、変換の遅延、常駐メモリも記録する。

暫定の選定基準は、2 秒時点で使える平均文字数が現行版を上回り、前文との矛盾や変換遅延が増えないこととする。
実際の試用では採用後の取り消しも記録する。
文体のずれや反復が残る場合は、上位モデルに絞り、複数文を入力にして区切り直後の一節だけに損失をかける LoRA を試す。
再入力までに生成が間に合わない場合は、推論速度と表示方法を先に見直す。

## 追試 1　MiniCPM5 日本語版と LFM3 Base

Core i7-1065G7、CPU 4 スレッド、llama.cpp b13332、Q4_K_M で各 6 例を 1 回ずつ実行した。
入力の末尾 2 トークンだけを再計算し、貪欲法で句点、改行、または 32 トークンまで生成した。
以下は停止文字を除いた出力と、リクエストから生成終了までの時間である。
実際の画面表示や入力停止の判定時間は含まない。

| 入力の末尾 | MiniCPM5 日本語版 | LFM3 Base |
|---|---|---|
| 金曜です。お手数ですが、 | 見積書の送付期限は金曜までに送付してください（1801 ms） | 見積書の送付期限は金曜です（799 ms） |
| 月曜です。お手数ですが、 | 見積書の送付期限は月曜とご理解ください（2058 ms） | 見積書の送付期限は月曜です（834 ms） |
| 資料が完成しました。 | ご依頼いただいた資料は、 2017年12月 に 開催された 2017年 東京国際フォーラム で（3823 ms、上限到達） | 昨日ご依頼いただいた資料が完成しました（764 ms） |
| オフィスに戻れないため、 | ブログを更新できず、申し訳ありません（1231 ms） | 休暇を取得して今週末に帰省する予定です（1083 ms） |
| 着いたら | 、そっと待っていてね（882 ms） | 、駅まで迎えに行くよ（617 ms） |
| 変更を反映するには | 、画面を再読み込みする必要があります（974 ms） | 、画面を再開する必要があります（1131 ms） |

LFM3 Base は最初の 3 例で前文をそのまま繰り返した。
MiniCPM5 は 3 例目で入力にない年月と会場を生成した。
次の比較では両モデルとも前文の反復と根拠のない具体情報を別々に集計する。
短い 6 例では長文脈の効果は判定できない。

### 再現方法

[MiniCPM5 の元ファイル](https://huggingface.co/nazunaex/MiniCPM5-2B-ja-cpt-v1/tree/35cae0cfd295d36dc3116a8c1128f4cbb1250542)を models/minicpm5-ja に置く。
[LFM3 Base の第三者量子化版](https://huggingface.co/mradermacher/LFM3-1.7B-Base-GGUF/tree/d38a4ad4d8c96fe96100848c5bc0cc058c4f298b)の Q4_K_M を models/LFM3-base.gguf に置く。
MiniCPM5 の変換には gguf 0.19.0 と NumPy を使った。
変換時の前処理は llama-bpe を指定し、評価時に元の tokenizer.json と入力 ID が一致することを 6 例で確認した。
他の文章での一致は未検証である。

```powershell
.venv/Scripts/python.exe -m scripts.pack_minicpm5_ja
build/llama-b13332/llama-quantize.exe build/minicpm5-ja-bf16.gguf models/minicpm5-ja-q4.gguf Q4_K_M 4
$env:PYTHONPATH = 'models/completion-eval/deps'
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/LFM3-base.gguf
```

## 追試 2　LFM3-1.7B-Base の追加学習

2026 年 12 月 17 日。学習用に PFN Japanese Mail Bench の合成メール 400 通と自作の合成文を使った。
既存の split_mail で抽出した文を連結したため、除外した文の前後が直接つながる場合がある。
開発用 50 通とテスト用 50 通は文書単位で分離し、両方とも学習用のサンプリングから除いた。
定型表現の重複はあり得る。

公式の LiquidAI/LFM3-1.7B-Base（52affabf8b04f9e77dda82287582feff984472a0）を Colab T4 で読み込み、24 層の MLP の gate、up、down にランク 8、alpha 16 の LoRA を追加した。
カーソルの左右を別々に符号化し、左 64 トークンを上限に、右の最大 20 トークンの交差エントロピーを最小化した。
先頭の重みは 3 倍とした。
バッチ 24、最大 256 更新、延べ 6,144 例で、32 更新ごとに開発用の重み付き損失が最小の重みを保存する設定とした。
CLI が 96 更新の表示後にタイムアウトしたため、採用した更新番号は未確認。
回収した重みで再測定した開発用損失は 4.116 から 2.432 に下がった。

### Windows での比較

追試 1 と同じ推論条件で、テスト用の読点後、句点後、その他を各 16 地点ずつ評価した。
同じメールから異なる種類の地点を選ぶ場合がある。
正解との先頭一致は停止文字を除いた文字単位で数えた。
実際の採用文字数や文章の妥当性は測っていない。

| 指標 | Base | LoRA |
|---|---:|---:|
| 2 秒以内の先頭一致文字数の合計 | 42 | 81 |
| 読点後の一致文字数 | 4 | 28 |
| 句点後の一致文字数 | 0 | 1 |
| その他の一致文字数 | 38 | 52 |
| 1 字以上一致した地点 | 8 | 15 |
| 6 字以上一致した地点 | 4 | 6 |
| 候補の先頭 6 字が入力中にある地点 | 15 | 1 |
| 空の応答 | 3 | 0 |
| 生成終了の中央値 | 815 ms | 1,444.5 ms |

句点後は引き続き課題がある。
「昨日ご依頼いただいた資料が完成しました。」に「ご期待に沿えず大変申し訳ございません」と続いた。
実用化前に、隣接した文を保持する学習データと、候補を表示しない判断を検証する。

### 再実行

1. リポジトリ直下で python -m scripts.lfm3_data を実行し、build/lfm3-fit.json だけを Colab の /content にアップロードする。
2. 同じ T4 カーネルで scripts/lfm3_load.py、scripts/lfm3_fit.py を順に実行する。CLI の exec には --timeout 600 を指定する。
3. /content/lfm3-best.npz を models/lfm3-pause.npz に回収し、セッションを停止する。今回の NPZ の SHA-256 は 0ae578608bd7478b31bd2acd646f032ec91e50c519d45ade95b313ecd17741d0。
4. Windows で以下を実行する。各候補の時刻と出力は build/pause-*-test.jsonl に記録する。

~~~powershell
.venv/Scripts/python.exe -m scripts.export_mail_adapter models/lfm3-pause.npz models/lfm3-pause.gguf --arch lfm3
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/LFM3-base.gguf --test
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/LFM3-base.gguf --adapter models/lfm3-pause.gguf --test
.venv/Scripts/python.exe -m scripts.lfm3_report
~~~

## 追試 3　MiniCPM5 日本語版の追加学習と選定

追試 2 の学習・開発・テストファイルを再利用した。
MiniCPM5 の全 42 層の MLP に同じランク 8 の LoRA を付け、入力 64 トークンの先頭に BOS を含めた。
Colab T4 で 256 更新を完了し、開発用損失が最小だった 224 更新（延べ 5,376 例）を選んだ。
損失は 3.258 から 2.245 に下がった。
モデルによってトークン分割が異なるため、損失は各モデル内で比較する。

| 48 地点での指標 | Mini 学習前 | Mini 学習後 | LFM3 学習前 | LFM3 学習後 |
|---|---:|---:|---:|---:|
| 2 秒以内の先頭一致文字数 | 38 | 83 | 42 | 81 |
| 読点後 | 3 | 21 | 4 | 28 |
| 句点後 | 3 | 4 | 0 | 1 |
| その他 | 32 | 58 | 38 | 52 |
| 1 字以上一致した地点 | 10 | 18 | 8 | 15 |
| 6 字以上一致した地点 | 3 | 6 | 4 | 6 |
| 先頭 6 字が入力中にある地点 | 3 | 2 | 15 | 1 |
| 生成完了の中央値（ms） | 1287 | 1655.5 | 815 | 1444.5 |

学習後の 2 秒以内の一致文字数は Mini が 4 地点で多く、LFM3 が 3 地点で多く、41 地点は同じだった。
31 通を単位に復元抽出した 1 万回のブートストラップで、合計差（Mini − LFM3）の 95% 区間は −21〜+27 字だった。
2 秒以内に生成を終えたのは Mini が 29 地点、LFM3 が 36 地点だった。
実行時刻は異なり、各地点 1 回の計測である。

現段階では応答時間と読点後の結果から LFM3 を優先する。
ただし句点後は両方とも 6 字以上の一致が 0 地点だった。
「見積書の送付期限は月曜です。お手数ですが、」に対し Mini は「現在の在庫状況を教えてください」、LFM3 は「期限までに提出をお願いいたします」と生成した。
大規模学習に先立ち、文を間引かずに隣接関係を保ったデータと新しい評価用文書を用意する。

追試 2 の手順で読み込みを scripts/mini_load.py に変更し、同じ scripts/lfm3_fit.py を実行する。
/content/mini-best.npz を models/mini-pause.npz に回収する。
NPZ の SHA-256 は 650c86643eeaf1fbba21e1a4c2f6c09fed119154d429ede26d9a0721f6d82bdf。

~~~powershell
$env:PYTHONPATH = 'models/completion-eval/deps'
.venv/Scripts/python.exe -m scripts.export_mail_adapter models/mini-pause.npz models/mini-pause.gguf --arch llama
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf --test
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf --adapter models/mini-pause.gguf --test
.venv/Scripts/python.exe -m scripts.lfm3_report minicpm5-ja-q4 mini-pause LFM3-base lfm3-pause
.venv/Scripts/python.exe -m scripts.compare_pause
~~~

## 追試 4　MiniCPM5 の隣接文を使った追加学習

MiniCPM5-2B-ja-cpt-v1 の元の重みから全 42 層の MLP にランク 8、alpha 16 の LoRA を新たに学習した。
前回の重みは比較用に残した。
入力履歴や個人メールは使っていない。

- [LLM-jp magpie-sft-v1.0](https://huggingface.co/datasets/llm-jp/magpie-sft-v1.0/tree/4f949e18cfa01d99abe6f92e5629157d69737e6d) の同じ発言内で隣り合う文から 24,576 組を採用した。うち 20,490 組が業務関連語に一致した。先に別の対話から評価 48 組と開発 96 組を確保した。
- PFN の従来の学習用 400 通から隣り合う 1,229 組を抽出し、復元抽出で 7,168 例を作った。自作テンプレートの 1,024 例も加えた。
- 合計 32,768 例。原則 1 例につき次文の冒頭と文中 3 地点で分割し、各区間の先頭から最大 10 トークンに損失をかけた。冒頭の最初のトークンを 4 倍、他の分割点の最初を 3 倍とした。1 回の順伝播で複数地点を学習するため、前の分割が後のトークン化に影響する。
- 全 1,024 更新で延べ 131,055 地点。1 更新は 32 例。学習率は最初の 640 更新が 0.00012、次の 256 更新が 0.00006、最後の 128 更新が 0.00003。後半 384 更新はメールと自作文の比率を 10% から 50% に上げた。
- 開発用の合成対話と業務メールの重み付き損失を 64 更新ごとに測り、合計が最低の 960 更新（30,720 例）を回収した。合成対話は 3.064 から 2.142、メールは 3.261 から 2.428 に下がった。学習全体の地点数には採用時点以降の更新を含む。

### 再現方法

1. scripts.lfm3_data を実行済みの環境で python -m scripts.mini_prepare を実行する。build/mini-mail.json を Colab T4 の /content にアップロードする。
2. 同じカーネルで build/mini_setup.py、scripts/mini_corpus.py、scripts/mini_scale.py の順に実行する。CLI の exec には --timeout 3600 を指定した。
3. /content/mini-held.json と /content/mini-scale.npz をそれぞれ build と models に回収し、セッションを終了する。
4. 以下の手順で変換と評価を行う。前回の業務メールの測定結果も集計に使う。

~~~powershell
$env:PYTHONPATH = 'models/completion-eval/deps'
.venv/Scripts/python.exe -m scripts.export_mail_adapter models/mini-scale.npz models/mini-scale.gguf --arch llama
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf --adapter models/mini-pause.gguf --adjacent
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf --adapter models/mini-scale.gguf --adjacent
.venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf --adapter models/mini-scale.gguf --test
.venv/Scripts/python.exe -X utf8 -m scripts.mini_report
~~~

### 評価結果

Windows で各地点を 1 回ずつ測った。数値は前回版 → 今回版の順に示す。

| 指標 | 合成対話 48 地点 | 業務メール 48 地点 |
|---|---:|---:|
| 2 秒以内の先頭一致文字数 | 14 → 62 | 83 → 69 |
| 句点後 | 5 → 42 | 4 → 6 |
| 読点後 | 9 → 20 | 21 → 21 |
| その他 | 対象外 | 58 → 42 |
| 6 字以上一致した地点 | 0 → 3 | 6 → 4 |
| 2 秒以内に生成完了した地点 | 11 → 26 | 29 → 16 |
| 生成完了の中央値 | 2,984 → 1,923 ms | 1,656 → 2,554 ms |

生成途中の文字を含む。候補全体を一括表示した場合の採用文字数とは異なる。
合成対話での改善が大きく、メールの文中補完は後退した。
同じ合成データセットの別文書で評価したため、日常会話への一般化は未確認。
配布版への切り替えは行っていない。

## 追試 5　Rank の比較と文脈にある情報の引き継ぎ

2026 年 12 月 18 日。前回版 mini-scale を残し、今回版を models/mini-quality.gguf に保存した。
このファイルは models/minicpm5-ja-q4.gguf と一緒に使う LoRA である。
リポジトリ直下の try-mini-quality.cmd を実行すると、1 行ずつ入力して続きの候補を試せる。
空行で終了する。アプリの既定設定は変更していない。

### 選定

前回の Rank 8 の重みを初期値とし、Rank 32 では追加した成分の出力側をゼロにして開始した。
いずれも全 42 層の MLP が対象で、alpha は Rank の 2 倍。
学習例の構成は合成対話 50%、メール 35%、前文の情報を使う自作例 10%、従来の自作例 5%。
1 地点ずつ入力と続きのトークンを分け、入力末尾 64 トークンから続きの最大 18 トークンを学習した。
先頭の重みは 4 倍。自作例の開発用は学習側と同じひな形の別の組み合わせであり、未知の表現への汎化は測れない。

同じ 3,072 例で 128 更新した。開発用の重み付き損失は合成対話、メール、自作例の順に Rank 8 が 2.318、2.703、0.316、Rank 32 が 2.315、2.706、0.188 だった。
合成対話とメールの損失に自作例の損失の 15% を加えて比較し、Rank 32 を選んだ。
改めて初期値から 640 更新を実行し、同じ指標が最小だった 256 更新、延べ 6,144 例の重みを採用した。
学習データと学習方法も変えているため、前回版との差を Rank の効果だけには帰せない。

### Windows での比較

2 秒以内の正解との先頭一致文字数を、停止文字を除いて合計した。
1 地点につき 1 回、入力末尾 2 トークン以外を処理済みの条件で測った。

| 評価対象 | 前回版 | 今回版 |
|---|---:|---:|
| 新規の合成対話 96 地点 | 157 | 160 |
| 既存の合成対話 48 地点 | 62 | 53 |
| 業務メール 48 地点 | 69 | 84 |
| 上記 192 地点合計 | 288 | 297 |
| 自作の情報引き継ぎ 64 地点 | 4 | 421 |

自作課題では曜日、時刻、場所、書類名のうち正解に含まれる値の集合と出力から抽出した集合が一致したのは 0 件から 48 件に増えた。
評価用の 4 種のひな形と書類名・場所は学習と分けたが、課題の構造は近い。
この指標は省略や追加の言及も不一致と数え、文意の正しさを保証しない。
「十八時」を「十八日」とする誤りもあった。
業務メールでは文中の先頭一致が 42 字から 63 字に増えた一方、句点後は 6 字から 0 字に減った。
通常の 192 地点で 6 字以上一致したのは 14 件から 16 件。実際の採用率は未測定。

### 再現手順

追試 4 の環境で python -m scripts.quality_data を実行する。
Colab T4 の /content に build/mini-mail.json、build/quality-train.json、models/mini-scale.npz を同名で置く。
build/mini_setup.py、scripts/mini_corpus.py、scripts/quality_corpus.py、scripts/quality_fit.py を同一カーネルで順に実行する。
quality_corpus.py は前回と同じ固定版の対話ファイルの行順に依存する。
/content/quality-fresh.json を build に、/content/quality-32.npz を models/mini-quality.npz に回収する。

~~~powershell
$env:PYTHONPATH = 'models/completion-eval/deps'
.venv/Scripts/python.exe -m scripts.export_mail_adapter models/mini-quality.npz models/mini-quality.gguf --arch llama --rank 32
foreach ($model in 'mini-scale','mini-quality') {
    foreach ($group in '--quality','--test','--adjacent') {
        .venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf --adapter "models/$model.gguf" $group
    }
}
.venv/Scripts/python.exe -m scripts.quality_report mini-scale mini-quality
.venv/Scripts/python.exe -X utf8 -c "from scripts.mini_report import report; [report(m,a) for m in ('mini-scale','mini-quality') for a in (True,False)]"
~~~

今回版 GGUF の SHA-256 は 8c5a37e2daa1cfa4f0aa0df0a91f556e0c44486f32dda003095854f3eee0f058。

## 追試 6　Rank 8 で Attention の追加を比較

前回の mini-scale と同じ元モデル、学習データ、順序、バッチ、学習率、MLP 初期化を使った。
全 42 層の Q、K、V、O にランク 8、alpha 16 の LoRA を追加した。
追試 5 の情報引き継ぎ用の訓練例も評価例も含まない。

両モデルとも 1,024 更新まで 64 更新ごとに合成対話とメールの開発用損失の合計を測り、各モデルで最小だった時点を採用した。
MLP 版は 960 更新で 4.570、Attention 版も 960 更新で 4.551。Attention 版の 1,024 更新時点は 4.566 だった。
Windows で Q4_K_M に各 LoRA を適用した。MLP 版は保存済みの測定結果を使った。

| 一般評価 | MLP | MLP ＋ Attention |
|---|---:|---:|
| 2 秒以内の先頭一致文字数（192 地点） | 288 | 288 |
| うち句点後（88 地点） | 153 | 168 |
| うち読点後（88 地点） | 93 | 72 |
| うちその他（16 地点） | 42 | 48 |
| 6 字以上一致した地点 | 14 | 17 |
| 生成終了時間の中央値 | 2,198.5 ms | 2,672 ms |

地点別の一致文字数は Attention 版で 6 地点増加、8 地点減少、178 地点同じ。
生成終了時間は別の時間帯に各 1 回測っており、速度差の原因は特定できない。
この比較では全体の精度向上を確認できず、既定のモデルは変更しなかった。

追試 4 の準備後、Colab で MINI_ATTENTION = True を設定して scripts/mini_scale.py を実行する。
/content/mini-attn.npz を models/mini-attn.npz に回収する。
変換した GGUF の SHA-256 は cdff15fd472803f6bba01dd40f339f75e5b8d601753fe9c98f30d4baec606012。

~~~powershell
$env:PYTHONPATH = 'models/completion-eval/deps'
.venv/Scripts/python.exe -m scripts.export_mail_adapter models/mini-attn.npz models/mini-attn.gguf --arch llama
foreach ($group in '--test','--adjacent','--fresh') {
    .venv/Scripts/python.exe -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf --adapter models/mini-attn.gguf $group
}
.venv/Scripts/python.exe -X utf8 -m scripts.attn_report
~~~

## 追試 7　文脈長と生成方式

mini-scale（MLP のみ、Rank 8）を固定した。追試 4 と同じ Magpie のうち、採用した学習・開発用の文に一致する発言を含む対話を除外し、1 対話につき 1 地点を抽出した。
同じ発言内で直前の 512 文字に句点が 3 個以上ある位置を選び、句点後、読点後、文中を各 64 地点とした。長い合成対話に限った新規の評価で、追試 6 の 192 地点とは異なる。

T4 では元モデルと LoRA を合成して FP16 で実行した。最大 24 トークン、句点または改行までの先頭一致文字数の合計を示す。時間制限はない。
上位 3 件の上限は幅 3 のビーム探索の出力から、正解を参照して各地点で最も長く一致する候補を選んだ値である。

| 文字数 | Greedy | ビーム 1 位 | 上位 3 件の上限 | Greedy で 6 字以上一致 |
|---|---:|---:|---:|---:|
| 32 | 213 | 221 | 257 | 10 |
| 128 | 345 | 325 | 375 | 19 |
| 512 | 369 | 360 | 458 | 27 |

Greedy の 32 字から 128 字への変更は 46 地点で改善、11 地点で悪化した。対話単位で 1 万回復元抽出した合計差の 95% 区間は +60〜+210 字。
128 字から 512 字では 19 地点で改善、18 地点で悪化し、区間は −34〜+86 字だった。

Windows CPU 4 スレッド、Q4_K_M と別読み込みの LoRA で各区分の先頭 2 地点ずつを測った。
入力末尾 2 トークンを残して先読みした処理時間の中央値は 32、128、512 字の順に 0.55、1.91、7.15 秒。
その後の Greedy 完了の中央値は 1.67、1.44、1.80 秒。128 字の幅 3 は 3.46 秒。
CPU 版は KV を共有して 3 系列をまとめて計算した。GPU 版と実装・精度・停止判定が異なるため、192 地点での 2 秒時点の精度は未測定。

再現時は追試 4 の準備後、models/mini-scale.npz も /content に置き、同じ Colab カーネルで build/mini_setup.py、scripts/mini_corpus.py、scripts/infer_compare.py を実行する。
/content/infer-*.json の 7 ファイルを build に回収し、Windows で python -m scripts.infer_cpu、python -m scripts.infer_report の順に実行する。

## 追試 8　長い文脈での継続学習

mini-scale の Rank 8、MLP のみの LoRA から 2 種類の継続学習を行った。
固定版 Magpie の対話から、追試 7 の各入力末尾 96 文字を含む対話全体を除外した。全 192 地点の照合を確認した。
1 対話 1 地点とし、句点後、読点後、文中を各 1,024 地点、開発用は各 32 地点に分けた。
同じ出典を使った実験であり、出典をまたいだ汎化や実際の利用者の採用率は評価していない。

長文脈版は左 512 文字（BOS を除き 159〜408 トークン、中央値 298）、対照版は同じ入力の末尾 64 トークンで学習した。
入力の後に続く最大 20 トークンの損失を使い、先頭は 4 倍に重み付けした。
同じ順序で 1 更新あたり 16 例を使い、GPU メモリに合わせて勾配を蓄積した。
学習率は前半 0.00004、後半 0.00002。32 更新ごとに開発用 96 地点を 128 文字と 512 文字で測り、損失の合計が最小の重みを各モデルで選んだ。
両方とも 192 更新目を採用した。開発用損失は 128 字、512 字の順に、前回版 1.638、1.446、対照版 1.542、1.367、長文脈版 1.536、1.356 だった。

### 追試 7 と同じ 192 地点での評価

T4、FP16、Greedy、最大 24 トークンで時間制限なし。前回版は保存した結果を再集計した。
数値は正解と先頭から一致した文字数の合計。

| 推論時の入力 | モデル | 句点後 | 読点後 | 文中 | 合計 | 6 字以上の地点 |
|---|---|---:|---:|---:|---:|---:|
| 128 字 | 前回 | 78 | 112 | 155 | 345 | 19 |
| 128 字 | 対照 | 64 | 112 | 165 | 341 | 21 |
| 128 字 | 長文脈 | 64 | 118 | 162 | 344 | 22 |
| 512 字 | 前回 | 76 | 142 | 151 | 369 | 27 |
| 512 字 | 対照 | 61 | 119 | 180 | 360 | 27 |
| 512 字 | 長文脈 | 61 | 119 | 179 | 359 | 27 |

長文脈版から対照版を引いた合計差の 95% ブートストラップ区間は 128 字で −15〜+25 字、512 字で −19〜+16 字だった。
512 字では対照版と一致文字数が同じ地点が 185、増加が 4、減少が 3 だった。
この条件で学習時の文脈を延ばす効果は確認できなかった。前回版を維持する。

### 再現

追試 4 の build/mini_setup.py を使い、Colab の /content に models/mini-scale.npz と追試 7 の build/infer-cases.json を置く。
同一カーネルで build/mini_setup.py、scripts/long_data.py、scripts/long_fit.py、scripts/long_eval.py を順に実行する。
mini-long.npz と mini-short.npz を models に、long-results.json を build に回収する。

~~~powershell
foreach ($name in 'mini-long','mini-short') {
    .venv/Scripts/python.exe -m scripts.export_mail_adapter "models/$name.npz" "models/$name.gguf" --arch llama
}
.venv/Scripts/python.exe -m scripts.long_report
~~~

長文脈版 models/mini-long.gguf の SHA-256 は ec3cc78b343779629c1fe906b28ddff2d1e8e7cfd622c2fb7093191965f6b972。
Windows の Q4_K_M で 6 地点、各 2 入力長の生成を確認した。
