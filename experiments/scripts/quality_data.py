"""Synthetic grounded Japanese continuations, no editor data."""
import json
import random
from pathlib import Path


def grounded(n, seed, held=False):
    r = random.Random(seed)
    docs = ('提案書 領収書 申請用紙 写真 原稿'.split() if held else
            '契約書 請求書 報告書 企画書 発注書 仕様書 資料 納品書 作業記録 日程表 議事録'.split())
    seen = set()
    while len(seen)<n:
        doc = r.choice(docs)
        day = r.choice('月 火 水 木 金 土 日'.split())+'曜日'
        place = r.choice(('市民ホール 南改札 研修室'.split() if held else
                          '受付 正面玄関 会議室 東口 駅前 西口 大ホール 図書館 本社 ロビー'.split()))
        time = r.choice(['午前九時','午後二時','午後三時','十時半','七時','十八時','正午'])
        action = r.choice(['送付','提出','確認','返送'])
        intro = r.choice(['恐縮ですが、','つきましては、','恐れ入りますが、','お手数ですが、','お忙しいところ恐縮ですが、'])
        date = r.choice(['来週の','今週の',''])+day
        event = r.choice(['説明会','研修','打ち合わせ','懇親会','勉強会'])
        tail = r.choice(['をお願いいたします。','をお願いします。','をお願いできますでしょうか。'])
        if held:
            examples = [
                (f'{doc}は{date}が締め切りとなります。お手数をおかけしますが、',f'{date}までにご提出ください。'),
                (f'{event}は{place}で行うことになりました。当日は',f'{place}にお集まりください。'),
                (f'{time}に{place}で会おうよ。じゃあ、',f'{time}に{place}で待ってるね。'),
                (f'{doc}をメールに添付しました。お時間のあるときに',f'{doc}をご確認ください。')]
        else:
            examples = [
                (f'{doc}の{action}期限は{date}です。'+intro,f'{date}までに{doc}のご{action}'+tail),
                (f'{date}に{doc}が必要です。'+intro,f'{date}までにお送りください。'),
                (f'{doc}の締め切りは{date}に変更されました。',f'{date}までにご提出ください。'),
                (f'{event}の会場は{place}です。当日は',f'{place}にお越しください。'),
                (f'{event}は{time}から{place}で開催します。',f'{time}までに{place}にお集まりください。'),
                (f'{place}で{time}に待ち合わせしよう。それじゃ、',f'{time}に{place}で会おうね。'),
                (f'{time}には{place}に着くと思う。',f'{place}に着いたら連絡するね。'),
                (f'{doc}を添付いたします。'+intro,f'添付の{doc}をご確認ください。'),
                (f'{doc}の準備が整いました。',f'{doc}をお送りしますので、ご確認をお願いいたします。'),
                (f'{event}の開始時刻が{time}に変更になりました。',f'{time}からのご参加をお願いいたします。')]
        pair = r.choice(examples)
        if pair not in seen:
            seen.add(pair)
            yield pair


if __name__ == '__main__':
    for key,n,seed in [('train',1500,817),('held',64,153)]:
        rows = list(grounded(n,seed,key=='held'))
        Path(f'build/quality-{key}.json').write_text(json.dumps(rows,ensure_ascii=False),'utf8')
