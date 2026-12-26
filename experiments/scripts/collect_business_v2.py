import json,re,zipfile,random,subprocess,unicodedata,hashlib,statistics
from pathlib import Path
from collections import defaultdict
from scripts.june_data import split_mail
D=Path('build/business-v2')
pool=defaultdict(list)
hold=json.loads(Path('build/biz.json').read_bytes())
def extract(kind,doc,url,body,origin,author):
    body=body.replace('\r\n','\n').replace('\r','\n')
    for block in re.split(r'\n\s*\n',body):
        prev=''
        for s in re.split('(?<=。)',block.strip()):
            s=s.strip()
            if re.search('△|▲|××|●|◇|■■|□□|ＸＸ|上段|下段|右図|左図|前年比|図表|グラフ|[0-9０-９]％',s):
                prev=''
                continue
            if not s.endswith('。') or not 6<=len(s)<=145 or re.search(r'[<>\[\]○〇＠@#＊*□■【】|\x60]|https?://|XX|氏名|署名|資料[１２３４５６７８９０0-9]|ページ|[0-9０-９]{4}',s) or not re.match('[一-鿿ぁ-んァ-ヶ]',s) or s.count('（')!=s.count('）') or s.count('「')!=s.count('」'):
                prev=''
                continue
            cuts=[i+1 for i,c in enumerate(s) if c=='、' and 6<=i<len(s)-12]
            if len(prev)>=12 and len(s)>=12:
                cuts.insert(0,0)
            if cuts and len(prev)>=12:
                k=cuts[0] if len(cuts)==1 or len(pool[kind])%2==0 else cuts[1]
                left=prev+s[:k]
                while len(left)>512:
                    left=left.split('。',1)[1]
                pool[kind].append(dict(doc=doc,url=url,author=author,origin=origin,left=left,right=s[k:],sentence=s))
            prev=prev+s
            while len(prev)>512:
                prev=prev.split('。',1)[1]

def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()

pf=Path('models/pfnet-mail.jsonl')
split_mail(pf)
rows=[json.loads(s) for s in pf.read_bytes().splitlines()]
random.Random(931).shuffle(rows)
for r in rows[:400]:
    rel=r['sender_receiver_relation']
    if rel.startswith('社員'):
        body=r['gold_answer'].split('件名：')[-1].partition('\n')[2]
        extract('社外メール' if '顧客' in rel or '取引先' in rel else '社内メール',r['uid'] if 'uid' in r else hashlib.sha256(body.encode()).hexdigest()[:15],'https://huggingface.co/datasets/pfnet/japanese-mail-bench',re.sub(r'\s*\n\s*','',body),'合成','Preferred Networks')
for line in Path('scripts/business_v2_urls.txt').read_text().splitlines():
    f,url=line.split()
    raw=subprocess.check_output(['pdftotext','-enc','UTF-8',str(D/f),'-']).decode().replace('\r','').replace(' ','')
    for i,page in enumerate(raw.split('\f')):
        if i<(2 if f.startswith('minutes') else 4): continue
        text=re.sub(r'(?<!\n)\n(?!\n)','',page)
        extract('報告書' if f.startswith('report') else '会議発言録',f,url,text,'公開文書','内閣府')
with zipfile.ZipFile('build/freee-a11y.zip') as z:
    files=[f for f in z.namelist() if '/ja/source/' in f and f.endswith('.rst')]
    random.Random(8923).shuffle(files)
    for i,f in enumerate(files):
        if i%7 in (0,1):continue
        if any(s in z.read(f).decode() for part in ('dev','test') for _,s in hold[part]['technical']):
            continue
        path=f.split('/',1)[1]
        extract('技術文書',path,'https://github.com/freee/a11y-guidelines/blob/bc24ea044958a6c658c8e0d1f376079bb069703d/'+path,z.read(f).decode().replace('。\n','。'),'公開文書','フリー株式会社')
for line in Path('build/gov-faq.jsonl').read_bytes().splitlines():
    r=json.loads(line)
    if r['copyright'] in ('デジタル庁','経済産業省','特許庁'):continue
    if re.search('システム|手続|申請|提出|書類|変更|登録',r['Answer']):
        extract('手続案内',r['url'],r['url'],r['Answer'].replace('\n',''),'公開文書',r['copyright'])
for group,kind in [('chat','業務チャット'),('notes','社内報告・議事メモ')]:
    for i,s in enumerate(Path(f'scripts/business_v2_{group}.txt').read_text('utf8').splitlines()):
        p,t=s.split('|')
        pool[kind].append(dict(left=p,right=t,doc=group+str(i+1),origin='合成・個別作成',author='AI生成',url='',sentence=p+t))

norm=lambda s:re.sub(r'[\W_0-9０-９]+','',unicodedata.normalize('NFKC',s))
reserve=[norm(p+s) for part in ('dev','test') for g in hold[part].values() for p,s in g]
seen=set()
grams=defaultdict(set)
kept=[]
for kind,group in pool.items():
    group.sort(key=lambda x:-len(x['left']))
    docs=defaultdict(int)
    results=[]
    for r in group:
        key=norm(r['sentence'])
        if len(key)<10 or key in seen or any(key in x for x in reserve):continue
        if docs[r['doc']]>=8: continue
        g=frozenset(key[i:i+5] for i in range(len(key)-4))
        if any(len(g&other)>=.75*len(g|other) for word in g for other in grams[word]):continue
        for word in g:grams[word].add(g)
        docs[r['doc']]+=1
        seen.add(key)
        results.append(dict(category=kind,**r))
    kept+=results
    print(kind,len(group),len(docs),len(results),statistics.median(len(r['left']) for r in results) if results else 0)
(D/'candidates.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in kept),'utf8')
review=['# 業務補完の学習候補（未学習）','','各組の引用部分がカーソル左の原文、太字がその直後の学習対象。各分野の短めの例と長めの例を掲載。公開資料は改行や空白の整理と分割を行った。全件を学習に投入する予定はない。','']
selected=[]
for kind in pool:
    items=[r for r in kept if r['category']==kind]
    review.extend([f'## {kind}（候補 {len(items)} 件）',''])
    for target in (65,140,230):
        if not items: break
        r=min(items,key=lambda x:abs(len(x['left'])-target)+len(x['right']))
        items.remove(r)
        selected.append(r)
        link=f"[{r['author']}]({r['url']})" if r['url'] else r['author']
        review.extend([f"{link} ｜ {r['origin']} ｜ {r['doc']}",'',f"> {r['left']}",'',f"**{r['right']}**",''])
(D/'preview.md').write_text('\n'.join(review),'utf8')
(D/'preview.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in selected),'utf8')
