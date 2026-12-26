"""Build the 2k/2k/6k run. Run as python -m scripts.mailplus_prepare."""
import json, random, re, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from scripts.focus_job import write_job

root=Path("build/business-v2")
rd=json.loads((root/"rd.json").read_bytes())
biz=json.loads(Path("build/biz.json").read_bytes())
rng=random.Random(931)
prior=json.loads((root/"train-manifest.json").read_bytes())
rows=[r for r in prior if r[0].endswith("メール")]
assert len(rows)==411
def norm(s):
    return re.sub(r"[\W_0-9]+","",unicodedata.normalize("NFKC",s))

reserved=[norm(p+s) for part in ("dev","test") for g in ("external","internal") for p,s in biz[part][g]]
seen={norm(r[-1]) for r in rows}
candidates=defaultdict(list)
prints=[]
mails={}
for name,n in [("internal",80),("internal2",140),("external",80),("external2",155),("techmail",80),("techmail2",140)]:
    data=Path(f"scripts/extra_{name}.txt").read_text("utf-8-sig").splitlines()
    assert len(data)==n
    for i,text in enumerate(data,1):
        group="社内" if name.startswith("internal") or (name.startswith("tech") and i<=n//2) else "社外"
        doc=f"{name}-{i:03}"
        assert 65<=len(text)<=220 and text.endswith(("。","？")) and not re.search(r"○○|〇〇|△△|□□|https?://|@|件名：",text),doc
        t=norm(text)
        grams={t[j:j+5] for j in range(len(t)-4)}
        assert not any(len(grams & q)>.45*len(grams | q) for q in prints),doc
        prints.append(grams)
        mails[doc]=text
        start=0
        for sentence in re.findall(r"[^。？]+[。？]",text):
            end=start+len(sentence)
            punctuation=[start]+[start+m.end() for m in re.finditer("、",sentence)]
            phrases=[start+m.end() for m in re.finditer("について|ため|ので|では|には|から|は|を|が|に",sentence)]
            rng.shuffle(phrases)
            selected=[]
            for cut in punctuation+phrases:
                p,s=text[:cut],text[cut:end]
                key=norm(s)
                if len(p)<10 or not 10<=len(s)<=55 or len(key)<9 or key in seen:continue
                if any(key in h for h in reserved) or any(abs(cut-j)<8 for j in selected):continue
                if cut not in punctuation and cut-start<7:continue
                priority=(cut not in punctuation,len(selected),rng.random())
                candidates[group].append((priority,[group+"合成",doc,p,s]))
                selected.append(cut)
                seen.add(key)
                if len(selected)==2:break
            start=end

for group,pfn in [("社内",250),("社外",161)]:
    pool=sorted(candidates[group])
    print(group,len(pool))
    rows.extend(r for _,r in pool[:2000-pfn])

print(Counter(r[0] for r in rows),len({r[1] for r in rows if "合成" in r[0]}))
assert len(rows)==4000
rows.extend([r["topic"],r["doc"],r["left"],r["right"]] for r in rd["train"])
assert len(rows)==10000
dev=[pair for g in ("internal","external") for pair in biz["dev"][g][:20]]
dev.extend([r["left"],r["right"]] for r in rd["dev"])
test=json.loads(Path("build/focus-test.json").read_bytes())
test["rd"]=[[r["left"],r["right"]] for r in rd["test"]]
assert not {r[1] for r in rows}&{r["doc"] for r in rd["dev"]+rd["test"]}
assert len(set(r[3] for r in rows))==10000
Path("build/mailplus-test.json").write_text(json.dumps(test,ensure_ascii=False),"utf8")
(root/"mailplus-manifest.json").write_text(json.dumps(rows,ensure_ascii=False,indent=1),"utf8")
with (root/"mailplus.md").open("w",encoding="utf8") as f:
    print("# メールと研究開発の追加学習用データ\n\nメールはPFNとAI合成。研究開発は[科研費データベース（国立情報学研究所）](https://kaken.nii.ac.jp/)の情報を[hpprc/llmjp-kaken](https://huggingface.co/datasets/hpprc/llmjp-kaken)から取得し、文を分割して加工。太字が予測対象。\n",file=f)
    for i,(source,doc,p,s) in enumerate(rows):
        link=doc if i<4000 else f"[{doc}]({rd['train'][i-4000]['url']})"
        print(f"{i+1}. {source} {link}　{p}**{s}**\n",file=f)
write_job("mailplus",[r[2:] for r in rows],dev)
