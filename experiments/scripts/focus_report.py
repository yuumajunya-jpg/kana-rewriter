from collections import Counter
"""Compare against the saved office run and the newly measured clean base."""
from pathlib import Path
import json
from os.path import commonprefix

def read(name):
    return list(map(json.loads,Path("build/"+name+".jsonl").read_bytes().splitlines()))

base=read("focus-base")
focus=read("focus-focus")
names=dict(internal="社内メール",external="社外メール",technical="技術文書")
office=[(g,o,n) for tag,g,o,n in read("biz-cpu") if tag=="office" and g in names]
assert len(office)==len(base)==len(focus)==60
details=[]
scores=[]
for i,(b,f,(g,o,n)) in enumerate(zip(base,focus,office),1):
    assert b[:3]==f[:3] and b[0]==g
    _,p,s,bo,bn=b
    assert len(commonprefix([o,s.rstrip("。")]))==n
    scores.append((g,bn,n,f[4]))
    details.append(f"### {i}　{names[g]}\n\n入力　{p}\n\n- 正解　{s}\n- ベース　{bo or '（空）'}\n- 前回混合版　{o or '（空）'}\n- 今回　{f[3] or '（空）'}\n")
report=["# MiniCPM5 日本語版の補完比較","各欄は先頭一致文字数の合計と、6文字以上一致した件数。入力末尾2トークン以降を2秒で計測。混合版は過去の測定値。句点を除く。","|分野|ベース|前回混合版|今回|\n|---|---|---|---|"]
for key in [*names,None]:
    subset=[r for r in scores if key is None or r[0]==key]
    cells=[f"{sum(col)}文字 / {sum(n>=6 for n in col)}件" for col in list(zip(*subset))[1:]]
    report[-1]+="\n|"+names.get(key,"合計")+"|"+"|".join(cells)+"|"
print(report[-1])
for j in [1,2]:
    print(j,Counter((r[3]>r[j])-(r[3]<r[j]) for r in scores))
Path("build/focus-results.md").write_text("\n\n".join(report+details),"utf8")
