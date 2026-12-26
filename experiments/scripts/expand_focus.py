"""Review-only additions. Keep full sentences and source pointers."""
import csv,json,random,re,zipfile,unicodedata,sys
from pathlib import Path
from collections import Counter
root=Path("build/business-v2")
limit_per_file = 40 if "--extended" in sys.argv else 12
stem = "expanded40" if limit_per_file == 40 else "expansion"
biz=json.loads(Path("build/biz.json").read_bytes())
def norm(t):
    return re.sub(r"[\W_\d]+","",unicodedata.normalize("NFKC",t))
held=[norm(p+s) for name in ("dev","test") for group in biz[name].values() for p,s in group]
used=json.loads((root/"train-manifest.json").read_bytes())
seen={norm(s) for _,_,p,s in used}
seen_sent={norm((p+s)[:-1].split("。")[-1]) for _,_,p,s in used}
out=[]
def collect(source,doc,url,body,limit):
    n=0
    body=re.sub(r"<!--.*?-->|^```.*?^```[^\n]*","\n\n",body,flags=re.S|re.M)
    for block in re.split(r"\n\s*\n",body):
        if block.startswith(("#","-"," ","|","{",">")):continue
        block=re.sub(r"\[([^\]\n]+)\]\([^)\n]+\)",r"\1",block)
        prev=""
        for s in re.findall(r"[^。\n]+。",block):
            s=s.strip()
            if not re.fullmatch(r"[ぁ-んァ-ヶ一-鿿A-Za-z][ぁ-んァ-ヶ一-鿿々ー、。・「」（）a-zA-Z0-9 \-]{10,139}",s) or re.search(r"サンプル商事|テスト工業|製品[A-Z]|株式会社サンプル|〇|氏名|XX|xxx|以下の|下記|上記|図[0-9]|この章|このページ|次の例|次のよう|目現状|お世話になって|よろしくお願|様お疲れ|さんお疲れ",s) or any(s.count(a)!=s.count(b) for a,b in ["（）","「」"]):
                prev=""
                continue
            cuts=[i+1 for i,c in enumerate(s) if c=="、" and i>=8]
            if len(prev)>=15:cuts.insert(0,0)
            for k in cuts:
                p,t=prev+s[:k],s[k:]
                if not 12<=len(t)<=50 or len(p)>300 or norm(t) in seen or norm(s) in seen_sent:continue
                if any(norm(t) in h for h in held):continue
                seen.add(norm(t))
                seen_sent.add(norm(s))
                out.append(dict(source=source,doc=doc,url=url,left=p,right=t))
                n+=1
                if n>=limit:return
                break
            prev=(prev+s) if len(prev+s)<240 else s

mails=list(map(json.loads,Path("models/pfnet-mail.jsonl").read_bytes().splitlines()))
random.Random(931).shuffle(mails)
with (root/"mail-audit.csv").open(encoding="utf-8-sig") as f:
    for r,a in zip(mails,csv.DictReader(f),strict=True):
        assert str(r["id"])==a["PFN ID"]
        if "未採用" in a["区分"]:
            collect(a["区分"][:2],a["本文ID"],"https://huggingface.co/datasets/pfnet/japanese-mail-bench",r["gold_answer"].partition("\n")[2],3)

for source,file,repo,prefix in [
    ("Rust","book","rust-lang-ja/book-ja","src/ch"),
    ("Kubernetes","k8s","kubernetes/website","content/ja/docs/")]:
    with zipfile.ZipFile(root/(file+".zip")) as z:
        for f in sorted(z.namelist()):
            path=f.partition("/")[2]
            if path=="LICENSE":(root/(file+"-LICENSE")).write_bytes(z.read(f))
            if path.startswith(prefix) and path.endswith(".md"):
                collect(source,path,f"https://github.com/{repo}/blob/{z.comment.decode()}/{path}",z.read(f).decode(),limit_per_file)
for name,n in Counter(r["source"] for r in out).items():
    docs={r["doc"] for r in out if r["source"]==name}
    print(name,n,len(docs),len(docs-{d for _,d,_,_ in used}))
(root/f"{stem}.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in out),"utf8")
with (root/f"{stem}.md").open("w",encoding="utf8") as f:
    print("# 追加候補（未学習）\n\n太字が続き。リンク記法と前後の空白を除去し原文を分割。PFNの合成メール、Rust日本語版、Kubernetes contributors（CC BY 4.0）。各例に原典を記載。\n",file=f)
    for i,r in enumerate(out,1):
        print(f"{i}. [{r['source']}]({r['url']})　{r['left']}**{r['right']}**\n",file=f)

