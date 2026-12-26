"""Windows MiniCPM5 office time to first nonempty preview block."""
import json
from pathlib import Path
from statistics import median
from threading import Event
from time import perf_counter
from kana_rewriter.core import Config
from dataclasses import replace
from kana_rewriter.completion import blocks, load_predictor, PromptWindow

cfg = Config.load("config.mini-office.toml")
model = load_predictor(cfg)
cases = json.loads(Path("build/infer-cases.json").read_bytes())
event = Event()
original = model.llm.eval
counts = []

def count(tokens):
    counts.append(len(tokens))
    original(tokens)

model.llm.eval = count
def trial(prompt):
    counts.clear()
    t = perf_counter()
    first = next(blocks(model.generate(prompt, event), cfg.completion_max_chars), "")
    return dict(ms=round((perf_counter()-t)*1000,1), first=first, evaluated=sum(counts),
                tokens=len(model.previous)+1)

trial("先日はご確認いただき、")
results = []
with open("build/office-speed-adaptive.jsonl","w",encoding="utf8") as f:
    for j,i in enumerate((0,64,128,32,96,160,16,80,144,48,112,176)):
        text = cases[i][0]
        assert len(text)==512
        for limit in ((128,512) if j%2==0 else (512,128)):
            model.limit = limit
            window = PromptWindow.for_config(replace(cfg, completion_context_chars=limit))
            model.llm.reset()
            model.previous = []
            p = text[-limit:]
            for kind, prompt in (("cold",p[:-1]),("append",p),("slide",p+"あ")):
                selected = window.select(i, prompt[-limit:])
                row = dict(case=i,limit=limit,kind=kind,chars=len(selected),**trial(selected))
                print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
                results.append(row)
for kind in ("cold","append","slide"):
    for n in (128,512):
        rows=[r for r in results if r["kind"]==kind and r["limit"]==n and r["first"]]
        print(kind,n,len(rows),*[median(r[k] for r in rows) for k in ("ms","tokens","evaluated")])
model.llm.close()
