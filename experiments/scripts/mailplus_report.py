"""Generate aligned per-example comparisons on Windows, with prior timing runs labeled."""
from pathlib import Path
import json
from collections import Counter
from os.path import commonprefix

def load(name):
    return list(map(json.loads,Path(f"build/{name}.jsonl").read_bytes().splitlines()))

def combine(name):
    return load("focus-"+name)+load("rd-"+name)

labels={"internal":"社内メール","external":"社外メール","technical":"従来の技術文書（freee）","rd":"研究開発（科研費）"}
data=[combine("base"),combine("focus"),load("rd-mailplus")]
assert all(len(x)==90 for x in data)
details=[]
scores=[]
for i, records in enumerate(zip(*data,strict=True),1):
    g,p,s=records[0][:3]
    for row in records:
        assert row[:3]==[g,p,s] and len(commonprefix([s.rstrip("。"),row[3]]))==row[4]
    scores.append([g]+[r[4] for r in records])
    details.append(f"### {i}　{labels[g]}\n\n入力　{p}\n\n- 正解　{s}\n- ベース　{records[0][3] or '（空）'}\n- 前回667例　{records[1][3] or '（空）'}\n- 今回1万例（途中版）　{records[2][3] or '（空）'}\n")

head=["# 業務メールと研究開発の補完結果",
      "各欄は先頭一致の合計文字数と6文字以上一致した件数。WindowsのQ4モデルで入力末尾2トークンから2秒間を計測。ベースと前回の既存60問には以前の実測値を使用。研究開発30問は3モデルとも今回計測。",
      "メールはPFN Japanese Mail Bench、従来の技術文書はfreee、研究開発は[KAKEN（国立情報学研究所）](https://kaken.nii.ac.jp/)を加工。各課題の出典は business-v2/rd.json の test に記録。",
      "|分野|問数|ベース|前回667例|今回1万例（途中版）|\n|---|---:|---:|---:|---:|"]
for name,groups in [(label,[g]) for g,label in labels.items()]+[("研究開発（入力に正解全文がある例を除外）",["rd"]),("従来60問",list(labels)[:3]),("メールと研究開発",["internal","external","rd"])]:
    part=[row for row,(_,p,s,_,_) in zip(scores,data[0]) if row[0] in groups and not ("除外" in name and s in p)]
    cells=[f"{sum(c)}文字 / {sum(n>=6 for n in c)}件" for c in list(zip(*part))[1:]]
    head[-1]+=f"\n|{name}|{len(part)}|"+"|".join(cells)+"|"
    print(name,Counter((b>a)-(b<a) for _,_,a,b in part))
print(head[-1])
Path("build/mailplus-results.md").write_text("\n\n".join(head+details),"utf8")

