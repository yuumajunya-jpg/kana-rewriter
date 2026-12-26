"""Reconcile every PFN record with the completed focus run."""
import csv, hashlib, json, random, re
from collections import Counter, defaultdict
from pathlib import Path

root=Path("build/business-v2")
def read(file):
    return list(map(json.loads,file.read_bytes().splitlines()))

mails=read(Path("models/pfnet-mail.jsonl"))
random.Random(931).shuffle(mails)
used=Counter(doc for source,doc,_,_ in json.loads((root/"train-manifest.json").read_bytes()) if source.endswith("メール"))
candidates=defaultdict(list)
for r in read(root/"candidates.jsonl"):
    if r["category"].endswith("メール"):
        candidates[r["doc"]].append(r)
biz=json.loads(Path("build/biz.json").read_bytes())
held=[p+s for k in ["dev","test"] for g in ["internal","external","technical"] for p,s in biz[k][g][:20]]
rows=[]
extra=[]
seen=set()
for i,r in enumerate(mails):
    rel=r["sender_receiver_relation"]
    body=r["gold_answer"].split("件名：")[-1].partition("\n")[2]
    doc=hashlib.sha256(body.encode()).hexdigest()[:15]
    group="社外" if "顧客" in rel or "取引先" in rel else "社内"
    if i>=450: status="テスト枠"
    elif i>=400: status="検証枠"
    elif not rel.startswith("社員"): status=rel.split()[0]
    else:
        status=group+("採用" if used[doc] else "未採用")
        reasons=Counter()
        for c in candidates[doc]:
            p,s=c["left"],c["right"]
            if re.search(r"目現状|様お疲れ|さんお疲れ|最高です！|[:：_※◆]|[0-9]+[.][0-9]+|XX|[一-龥]氏",p+s): reasons["表記"]+=1
            elif len(s)>55: reasons["長さ"]+=1
            elif any(s in t for t in held): reasons["評価文と一致"]+=1
            elif s in seen: reasons["重複"]+=1
            else:
                seen.add(s)
                if not used[doc]: extra.append(c)
        if not used[doc]:print(rel,len(candidates[doc]),reasons)
    rows.append([r["id"],rel,status,doc,len(candidates[doc]),used[doc]])
assert sum(a[-1] for a in rows)==411
print(Counter(a[2] for a in rows),len(extra))
with (root/"mail-audit.csv").open("w",encoding="utf-8-sig",newline="") as out:
    csv.writer(out).writerows([["PFN ID","関係","区分","本文ID","候補数","採用数"]]+rows)
