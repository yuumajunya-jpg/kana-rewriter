"""Curate 2016+ engineering R&D records from hpprc/llmjp-kaken shards 09,10."""
import json, random, re
from collections import Counter, defaultdict
from pathlib import Path
import duckdb

root = Path("build/business-v2")
topics = {
    "材料・加工":"材料|薄膜|金属|樹脂|合金|結晶|セラミ|表面|粒子|高分子|接合|成形|鋼|繊維",
    "機械・製造":"機械|機構設計|ロボット|加工|装置|振動|流体|駆動|製造|摩擦|研削|制御|溶接|輸送|空力",
    "電気・光学":"電気|電子|電磁|回路|半導体|レーザ|光学|通信|光源|発光|照明|磁性|磁場|デバイス",
    "計測・解析":"計測|測定|検査|測量|検出|センサ|観測|画像|モニタリング|可視化|数値解析|推定|シミュレーション",
    "建設・環境":"建築|橋梁|コンクリート|地盤|地震|河川|津波|耐震|防災|斜面|気象|降雨|災害|土木|構造物|道路|海洋",
    "エネルギー・熱":"発電|電池|エネルギー|蓄電|放熱|伝熱|熱輸送|燃料|熱電|熱流|冷却|排熱|熱伝導|熱交換|風力|太陽光|電力",
}
exclude = re.compile("細胞|遺伝|タンパク|蛋白|医療|病|癌|がん|腫瘍|感染|細菌|ウイルス|微生物|培養|酵素|生体|バイオ|生物|化合物|治療|患者|免疫|薬剤|動物|マウス|臨床|ワクチン|毒素|暗号|攻撃|脆弱性|爆発|兵器|ゲノム|DNA|RNA|分子生|触媒|菌株|ヒト|神経|核酸")
noise = re.compile("出列記|適正した|研究費|経費|繰越|予算|旅費|物品費|年度|科研費|コロナ|学会|論文|研究代表|共同研究者|研究分担|大学|次年度使用|本申請|交付|[<>@#]|図[0-9０-９]|表[0-9０-９]|[①-⑳]")
action = re.compile("比較|結果|評価|分析|実験|観測|確認|試作|検証|測定|設計|改良|開発|検討|計測|解析|条件|精度|特性|試験|課題|必要|影響|向上|考えられ|改善")
table=duckdb.read_parquet([str(root/f"kaken{x}.parquet") for x in ("09","10")])
query = table.filter("regexp_matches(id, '^KAKENHI-PROJECT-(1[6-9]|2[0-4])[A-Z][0-9]+$')")
projects=defaultdict(list)
for id,title,body,url in query.project('id,title,text,url').fetchall():
    if not exclude.search(title+body) and any(re.search(p,title) for p in topics.values()):
        projects[id].append((title,body,url))
rng=random.Random(913)
ids=sorted(projects)
rng.shuffle(ids)
bins=defaultdict(list)
seen=set()
for id in ids:
    choices=[]
    for title,body,url in projects[id]:
        prev=""
        for s in re.findall(r"[^。\n]+。",body):
            s=s.strip()
            if not 12<=len(s)<=120 or noise.search(s) or not re.match(r"[ぁ-んァ-ヶ一-鿿]",s) or any(s.count(a)!=s.count(b) for a,b in ["（）","()","「」"]):
                prev=""
                continue
            cuts=[i+1 for i,c in enumerate(s) if c in "、，" and i>=6]
            if prev:cuts.append(0)
            rng.shuffle(cuts)
            for k in cuts:
                p,t=prev+s[:k],s[k:]
                if not 10<=len(t)<=48 or not 20<=len(p)<=220 or not action.search(s):continue
                if re.search(r"[0-9０-９]{2,}|[a-zA-Z]{4}",t) or not re.search("[ぁ-ん]",t):continue
                key=re.sub(r"[\W\d_]+","",t)
                if key in seen or len(key)<10:continue
                choices.append((key,dict(doc=id,title=title,url=url,left=p,right=t)))
                break
            prev=prev+s if len(prev+s)<168 else s
    if not choices:continue
    topic=min((g for g,pat in topics.items() if re.search(pat,title)), key=lambda g:len(bins[g]))
    rng.shuffle(choices)
    for key,row in choices[:6]:
        if key in seen:continue
        seen.add(key)
        bins[topic].append(dict(topic=topic,**row))

train=[]
dev=[]
test=[]
for topic,rows in bins.items():
    print(topic,len(rows),len(set(r["doc"] for r in rows)))
    held=set()
    for r in rows:
        if r["doc"] in held: continue
        if len(held)<10:
            (dev if len(held)<5 else test).append(r)
            held.add(r["doc"])
        else: train.append(r)
rng.shuffle(train)
train.sort(key=lambda r:len(bins[r["topic"]]))
chosen=[]
counts=Counter()
extra=[]
for r in train:
    if counts[r["topic"]]<1000:
        counts[r["topic"]]+=1
        chosen.append(r)
    else:extra.append(r)
rng.shuffle(extra)
chosen.extend(extra[:6000-len(chosen)])
print(len(chosen),len(set(r["doc"] for r in chosen)),Counter(r["topic"] for r in chosen))
assert len(chosen)==6000 and len(dev)==len(test)==30
assert len(set(r["right"] for r in chosen+dev+test))==6060
(root/"rd.json").write_text(json.dumps(dict(train=chosen,dev=dev,test=test),ensure_ascii=False,indent=1),"utf8")



