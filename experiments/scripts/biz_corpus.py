"""Colab mixed training sources. Use only complete sentences outside all tagged spans."""
import json,random,re
from collections import defaultdict


def business_corpus():
    rng = random.Random(6543)
    ds=json.load(open('/content/biz.json'))
    train,dev,test = [ds[k] for k in ('train','dev','test')]
    blocked = {p+s for p,s in test['chat']+test['report']}
    incident = []
    seen = set()
    for batch in table.iter_batches(512,columns=['text','document_type','spans']):
        for row in batch.to_pylist():
            if row['document_type'] not in ('セキュリティインシデント報告書','購入者問い合わせ記録','問い合わせ受付票','アクセス申請書'):
                continue
            for m in re.finditer(r'(?:^|[。\n])([^。\n]{20,90}。)',row['text']):
                if any(s['start']<m.end(1) and s['end']>m.start(1) for s in row['spans']):
                    continue
                line = m[1].strip()
                if not re.fullmatch('[ぁ-んァ-ヶ一-鿿々ー、。]+',line) or line in seen:
                    continue
                seen.add(line)
                incident.append(line)
    print('untagged',len(incident),flush=True)
    rng.shuffle(incident)
    def split(s):
        cuts=[i for i in range(5,len(s)-5) if s[i-1] in '、。はがをでにとも']
        i=rng.choice(cuts) if cuts else len(s)//2
        return s[:i],s[i:]
    custom = defaultdict(list)
    templates = {
        'chat': [
            '了解です！/承知しました。/ありがとうございます。/助かります！ こちらでも/念のため/後ほど/いったん 確認します。/試してみます。/見てみます。',
            'すみません、/申し訳ないです、/ごめんなさい、 前の会議が長引いていて/外出中のため/移動中なので/今席を外しているので 少しお待ちください。/戻り次第連絡します。/あとで確認します。',
            '先ほどの/昨日の/共有いただいた/例の 件ですが、/資料ですが、/修正ですが、 こちらで/私の方で/チームで 対応します。/確認しますね。/対応しておきます。',
            '今から/このあと/明日の午前中に/今日の夕方に 少し/ちょっと/五分ほど お話できますか？/相談してもいいですか？/打ち合わせできますか？',
            'お疲れさまです。/お疲れ様です！/こんにちは。 週次の資料を/議事メモを/修正内容を/最新版を 共有しました。/更新しました。/送ります。 確認お願いします。/ご確認ください！/よろしくお願いします。',
            '急ぎではありませんので、/お忙しいところすみませんが、/お手すきの際に、 内容の確認を/見直しを/チェックを お願いできますか？/お願いします！',
            'こちらの環境では/検証環境では/最新版では/本番では 今のところ/現時点では 問題なさそうです。/再現していません。/エラーは出ていません。',
            'もしよければ、/可能であれば、/お手数ですが、 画面のキャプチャを/ログを/資料を 送ってもらえますか？/共有してもらえますか？'],
        'report': [
            '検討の結果、/協議の結果、/関係者と調整の上、/本日の会議では、 新しい運用方法を/改善案を/対応方針を/変更案を 採用することとした。/改めて検討することになった。/次回までに整理する。',
            '今後の対応については、/今後は、/次の段階では、 各部門と連携し、/社内で調整の上、/現場の意見を聞きながら、 検討を進める。/具体的な方針を決定する。/必要な対策を講じる。',
            '作業の効率化を/業務負担の軽減を/品質の向上を/コスト削減を 目的として、/図るため、/目指し、 新たな仕組みを導入する。/運用の見直しを行う。/手順を統一する。',
            '導入後の/今月の/対象期間中の/直近の 状況について、/進捗について、/実績について、 担当者から報告があった。/以下にまとめる。/意見交換を行った。',
            '前月と比べて/前年同期に比べて/当初の想定より 利用者数は/問い合わせ件数は/受注件数は 増加した。/減少している。/大幅に増加している。']}
    for name,items in templates.items():
        for item in items:
            import itertools
            for parts in itertools.product(*(s.split('/') for s in item.split())):
                s=''.join(parts)
                if s not in blocked:
                    custom[name].append(split(s))
        rng.shuffle(custom[name])
        train[name]=custom[name]
    train['incident']=[split(s) for s in incident]
    print({k:len(v) for k,v in train.items()},flush=True)
    return train,dev,test


train,dev,test = business_corpus()

