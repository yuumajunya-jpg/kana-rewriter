"""Compare actual adaptive windows at the same cursor positions on Windows."""
from dataclasses import replace
import json
from pathlib import Path
from threading import Event
from time import perf_counter
from kana_rewriter.completion import PromptWindow, blocks, load_predictor
from kana_rewriter.core import Config

cfg = Config.load("config.mini-office.toml")
model = load_predictor(cfg)
cases = json.loads(Path("build/infer-cases.json").read_bytes())
event = Event()
evaluate = model.llm.eval
counts = []


def counted(tokens):
    counts.append(len(tokens))
    evaluate(tokens)


def reset():
    model.llm.reset()
    model.previous = []
    return PromptWindow.for_config(replace(cfg, completion_context_chars=model.limit))


def measure(window, text, stage, expected):
    counts.clear()
    start = perf_counter()
    prompt = window.select(i, text[-model.limit:])
    assert len(prompt) == expected and text.endswith(prompt)
    first = next(blocks(model.generate(prompt, event), cfg.completion_max_chars), "")
    elapsed = (perf_counter()-start)*1000
    row = dict(case=i, limit=model.limit, stage=stage, chars=len(prompt),
               tokens=len(model.previous)+1, evaluated=sum(counts), first=first, ms=round(elapsed,1))
    print(json.dumps(row,ensure_ascii=False),file=out,flush=True)


model.llm.eval = counted
next(model.generate("先日はご確認いただき、", event), "")
orders = [(128,256,512),(256,512,128),(512,128,256)]
with open("build/office-rollover.jsonl","w",encoding="utf8") as out:
    for j,i in enumerate((0,64,128,32,96,160)):
        text, ref = cases[i]
        for size in orders[j%3]:
            model.limit = size
            minimum = size//2
            measure(reset(), text, "cold", minimum)
            window = reset()
            # Advance the real selector one character at a time. Prefill just
            # before the boundary, then time successive single keystrokes.
            for end in range(512-size+minimum,511):
                window.select(i,text[:end][-size:])
            measure(window, text[:-1], "prefill", size-1)
            measure(window, text, "at_max", size)
            measure(window, text+ref[:1], "rollover", minimum)
            measure(window, text+ref[:2], "next", minimum+1)
model.llm.close()
