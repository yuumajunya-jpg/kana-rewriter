"""Domain filtering for Japanese synthetic sentences. No editor data."""
import re
import random
import json
import hashlib
import unicodedata

MAGPIE = 'llm-jp/magpie-sft-v1.0'
VERSION = '4f949e18cfa01d99abe6f92e5629157d69737e6d'
WORK = re.compile('会議|資料|担当|事業|部署|打ち合わせ|打合せ|提出|会社|弊社|貴社|業務|ご案内|ご確認|ご連絡|お願い|いたします|申し上げ|いただけ|いただき|頂き|頂け|いただけれ|頂戴|お送り|ご協力|お忙し|恐れ入り|お手数|ございます|幸いです|でしょうか|ご相談|納期|注文|対応|予定|報告|社内|顧客|お客様|契約|お知らせ|締切|承認|受付|申請|送付|発送|依頼|見積|請求|作業|検討|調整|完了|参加|ご利用|開催|変更|共有|進捗|返信|注文|ご質問|商品|開発|サービス|日程|計画|管理|プロジェクト|製品|検証|システム|ファイル|データ|設定|更新|環境|問題|エラー|修正|手順|確認')
POLITE = re.compile('ます|です|ください|下さい|ました|ません|でしょう|ましょう|でした|ますか|ですか|でしょうか|ませんか|おります')
BAD = re.compile(r'[〇○□■＠@【】［］<>（）「」\[\]／＊#*{}|=%\\]|XX|https?://|\d{4,}|AIとして|ユーザー|アシスタント|プロンプト|例文|以下の通り|以下のよう|ご質問ありがとう|お答えします|(.{2,8})\1\1')


def sentences(messages):
    for msg in messages:
        for part in re.split(r'(?<=。)|\n', msg['content']):
            s = part.strip()
            if not 16 <= len(s) <= 68 or not s.endswith('。') or BAD.search(s):
                continue
            if not re.match('[ぁ-んァ-ヶ一-龥]', s) or not POLITE.search(s[-9:]):
                continue
            yield s


def collect(file, forbidden, count=100000):
    rng = random.Random(778)
    bins = [[], []]
    seen = set()
    with open(file, encoding='utf8') as f:
        for line in f:
            for s in sentences(json.loads(line)['conversations']):
                if hashlib.sha256(s.encode()).hexdigest() in forbidden:
                    continue
                norm = re.sub(r'[A-Za-z0-9、。\s]+','',unicodedata.normalize('NFKC',s))
                if norm in seen:
                    continue
                seen.add(norm)
                bins[int(bool(WORK.search(s)))].append(s)
    chosen = []
    ends = {}
    for group in reversed(bins):
        rng.shuffle(group)
        for s in group:
            tail=s[-12:]
            if ends.get(tail,0) >= 12:
                continue
            ends[tail]=ends.get(tail,0)+1
            chosen.append(s)
            if len(chosen)==count:
                break
        if len(chosen)==count:
            break
    rng.shuffle(chosen)
    print('available',list(map(len,bins)),'selected',len(chosen),'work keywords',sum(bool(WORK.search(s)) for s in chosen),flush=True)
    return chosen

