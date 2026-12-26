"""Prepare clean training runs using only public sources. Run from project root."""
from pathlib import Path
import random, json, re
from collections import Counter
root=Path("build/business-v2")
rng=random.Random(123)
biz=json.loads(Path("build/biz.json").read_bytes())
groups=["internal","external","technical"]
dev=sum([biz["dev"][g][:20] for g in groups],[])
test={g:biz["test"][g] for g in groups}
reserved=[p+s for p,s in dev+sum(test.values(),[])]
rows=[]
seen=set()
def read(file):
    return list(map(json.loads,(root/file).read_bytes().splitlines()))
def add(data,source,limit,cap):
    rng.shuffle(data)
    docs=Counter()
    for r in data:
        p,s=r["left"],r["right"]
        if re.search(r"目現状|様お疲れ|さんお疲れ|最高です！|[:：_※◆]|[0-9]+[.][0-9]+|XX|[一-龥]氏",p+s):continue
        if s in seen or len(s)>55 or docs[r["doc"]]>=cap or any(s in t or p+s in t for t in reserved):continue
        seen.add(s)
        rows.append([source,r["doc"],p,s])
        docs[r["doc"]]+=1
        if docs.total()==limit:break
    print(source,docs.total(),len(docs))
for key in ["社内メール","社外メール"]:
    add([r for r in read("candidates.jsonl") if r["category"]==key],key,250,6)
add(read("nablarch-review.jsonl"),"Nablarch",240,3)
add([r for r in read("focus.jsonl") if r["origin"]=="公開訳書"],"Rust",16,1)
(root/"train-manifest.json").write_text(json.dumps(rows,ensure_ascii=False,indent=1),"utf8")
train=[r[2:] for r in rows]
print(len(train),len(dev))
Path("build/focus-test.json").write_text(json.dumps(test),"utf8")
if __package__:
    from .focus_job import write_job
else:
    from focus_job import write_job
write_job("focus", train, dev)

