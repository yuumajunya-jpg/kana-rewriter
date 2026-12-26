"""Build business splits. No local user mail or workspace chat."""
import random, re, json, hashlib, zipfile
from pathlib import Path
from collections import defaultdict
from scripts.june_data import split_mail

rng = random.Random(8923)
data = {k:defaultdict(list) for k in ('train','dev','test')}
sources = set()


def extract(text):
    prev = ''
    for s in re.split('(?<=。)|\n',text):
        s = s.strip()
        if not (12<=len(s)<=105 and s.endswith('。') and re.match('[一-鿿ぁ-んァ-ヶ]',s)
                and not re.search(r'[＠〇○＠@<>【】#*|{}「」＿\\]|https?://|\d{3}|XX|\x60|:ref:',s)):
            prev = ''
            continue
        cuts = [i for i in range(0,len(s)-7) if (i==0 and prev) or (i>=5 and s[i-1] in '、はをにでがと')]
        rng.shuffle(cuts)
        if cuts:
            i = min(cuts,key=lambda k:0 if k==0 or s[k-1]=='、' else 1)
            yield (prev+s[:i])[-128:],s[i:]
        prev = (prev+s)[-96:]


def add(split,category,text):
    data[split][category].extend(extract(text))


def prepare():
    src = Path('models/pfnet-mail.jsonl')
    split_mail(src)
    mails = [json.loads(l) for l in src.read_bytes().splitlines()]
    random.Random(931).shuffle(mails)
    for i,row in enumerate(mails):
        rel = row['sender_receiver_relation']
        if rel.startswith('社員'):
            key = 'external' if '顧客' in rel or '取引先' in rel else 'internal'
            add('train' if i<400 else 'dev' if i<450 else 'test',key,row['gold_answer'])
    raw = Path('build/gov-faq.jsonl').read_bytes()
    assert hashlib.sha256(raw).hexdigest()=='6c0b62f05ebac1c6130612f61d5d7d461ea75a276ecd04bb276b775043b2a4ca'
    for line in raw.splitlines():
        d=json.loads(line)
        if not re.search('手続|申請|提出|入力|確認|変更|書類|記載|受付|担当|登録|事業者',d['Answer']):
            continue
        org = d['copyright']
        split = 'test' if org in ('デジタル庁','経済産業省') else 'dev' if org=='特許庁' else 'train'
        add(split,'procedure',d['Answer'])
        sources.add((org,d['url']))
    with zipfile.ZipFile('build/freee-a11y.zip') as z:
        files = [f for f in z.namelist() if '/ja/source/' in f and f.endswith('.rst')]
        rng.shuffle(files)
        for i,f in enumerate(files):
            text = z.read(f).decode()
            add('test' if i%7==0 else 'dev' if i%7==1 else 'train','technical',text)
    for line in Path('tests/office_holdout.txt').read_text('utf8').splitlines():
        if line.startswith('['):
            name = line[1:-1]
        elif line:
            data['test'][name].append(tuple(line.split('|')))
    blocked = set()
    for split in ['test','dev','train']:
        for name,rows in data[split].items():
            rng.shuffle(rows)
            unique = []
            for p,s in rows:
                sentence = re.split('[。]',p)[-1]+s
                if sentence in blocked:
                    continue
                blocked.add(sentence)
                unique.append((p,s))
            print(split,name,len(unique))
            data[split][name]=unique[:20 if split=='test' else 40 if split=='dev' else 3200]
    Path('build/biz.json').write_text(json.dumps(data,ensure_ascii=False),'utf8')
    Path('build/biz-sources.tsv').write_text(''.join(f'{o}\t{u}\n' for o,u in sorted(sources)),'utf8')


if __name__=='__main__':
    prepare()
