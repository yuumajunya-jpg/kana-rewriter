"""Build a review batch only. Run after collect_business_v2.py."""
import json, random, re, zipfile
from pathlib import Path
from collections import defaultdict

root = Path("build/business-v2")
pool = defaultdict(list)
for line in (root/"candidates.jsonl").read_text("utf8").splitlines():
    r = json.loads(line)
    if r["category"] in ("社内メール","社外メール","技術文書","業務チャット"):
        pool[r["category"]].append(r)

for i,line in enumerate(Path("scripts/business_focus_chat.txt").read_text("utf-8-sig").splitlines()):
    left,right = line.split("|")
    pool["業務チャット"].append(dict(category="業務チャット",doc=f"focus{i+1}",url="",
        author="AI生成", origin="合成・個別作成",left=left,right=right,sentence=left+right))

with zipfile.ZipFile(root/"book.zip") as z:
    rev = z.comment.decode()
    for f in sorted(z.namelist()):
        path = f.partition("/")[2]
        if not re.fullmatch("src/ch.*[.]md",path):
            continue
        body = re.sub(r"<!--.*?-->", "", z.read(f).decode(), flags=re.S)
        body = re.sub(r"```.*?```","",body,flags=re.S)
        for paragraph in re.split(r"\n\s*\n",body):
            p = paragraph.replace("\n","").replace("*","").strip()
            if not re.fullmatch(r"[一-鿿ぁ-んァ-ヶa-zA-Z0-9。、！？「」（）ー ]{35,260}。",p):
                continue
            for m in re.finditer(r"[。、]",p):
                left,right=p[:m.end()],p[m.end():].split("。")[0]+"。"
                if len(left)>=23 and 12<=len(right)<=48 and not re.search("リスト|コード例|前章|次章|この章|図[0-9]",left+right):
                    pool["Rust"].append(dict(category="技術文書",doc=path,
                        url=f"https://github.com/rust-lang-ja/book-ja/blob/{rev}/{path}",
                        author="The Rust Project Developers / book-ja contributors",
                        origin="公開訳書",left=left,right=right,sentence=(left[:-1].split("。")[-1]+"、" if left.endswith("、") else "")+right))
    (root/"book-LICENSE-MIT").write_bytes(z.read(next(p for p in z.namelist() if p.endswith("/LICENSE-MIT"))))

rows=[]
seen=set()
rng=random.Random(931)
for key,n in [("社内メール",32),("社外メール",32),("業務チャット",32),("技術文書",16),("Rust",16)]:
    docs=set()
    rng.shuffle(pool[key])
    for r in pool[key]:
        s=r["left"]+r["right"]
        if r["doc"] in docs or r["right"] in seen or len(r["right"])>55:
            continue
        if re.search(r"目現状|様お疲れ|さんお疲れ|最高です！|[:：_※◆]|よろしくお願|お世話になって|幸いです。$|第[0-9]+章",s):
            continue
        if any(s.count(a)!=s.count(b) for a,b in ["「」","（）"]):
            continue
        docs.add(r["doc"])
        seen.add(r["right"])
        rows.append(r)
        if len(docs)==n:
            break
    print(key,len(docs))
with (root/"focus.jsonl").open("w",encoding="utf8") as out, (root/"focus.md").open("w",encoding="utf8") as md:
    print("# 学習候補の確認用一覧\n\n太字は学習させる続き。メールはPFNの合成データ、チャットはAIによる個別作成。技術文書はfreeeとRust日本語版から抽出。\n",file=md)
    for i,r in enumerate(rows,1):
        print(json.dumps(r,ensure_ascii=False),file=out)
        src=f"[{r['author']}]({r['url']})" if r["url"] else r["author"]
        print(f"### {i}　{r['category']}　{r['origin']}\n\n{r['left']}**{r['right']}**\n\n{src}　{r['doc']}\n",file=md)

