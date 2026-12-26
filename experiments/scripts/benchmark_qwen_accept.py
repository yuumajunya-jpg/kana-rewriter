"""Replay Alt+Enter; test whether generated state helps after re-tokenization."""
from scripts.benchmark_qwen_caret import cases, Config, load_predictor
from kana_rewriter.completion import PromptWindow, blocks
from threading import Event
from time import perf_counter
from pathlib import Path
import numpy as np
import json, random


def main():
    model=load_predictor(Config.load('config.qwen-onnx.toml'))
    step=model.step
    cancel=Event()
    rng=random.Random(42)
    sample=rng.sample([p for i,p,_ in cases() if i%8==0 and len(p)==80],30)
    rows=[]
    for i,left in enumerate(sample):
        window=PromptWindow()
        before=window.select(1,left)
        ids=model.tokenizer.encode(before,add_special_tokens=False).ids
        generated=[]
        def record(batch,offset,state,cancel):
            logits,updated=step(batch,offset,state,cancel)
            if offset:
                ids.extend(batch)
                generated.append((ids.copy(),updated))
            return logits,updated
        model.step=record
        model.states.clear()
        text=''.join(blocks(model.generate(before,cancel)))
        model.step=step
        if not text:
            continue
        after=window.select(1,(left+text)[-80:])
        tokens=model.tokenizer.encode(after,add_special_tokens=False).ids
        base=model.states[-1]
        useful=[(p,s) for p,s in generated if len(p)<len(tokens) and tokens[:len(p)]==p]
        times=[0,0]
        heads=[None,None]
        for which in ([0,1] if i%2 else [1,0]):
            model.states.clear()
            model.states.append(base)
            if which and useful:
                model.states.append(useful[-1])
            start=perf_counter()
            heads[which]=next(model.generate(after,cancel),None)
            times[which]=(perf_counter()-start)*1000
        rows.append([bool(useful),heads[0]==heads[1],*times])
    Path('build/q08/accept.json').write_text(json.dumps(rows))
    print(len(rows),'useful',sum(x[0] for x in rows),'changed',sum(not x[1] for x in rows),
          'P50/P90',np.percentile(np.array(rows)[:,2:],[50,90],axis=0).round(1))


if __name__=='__main__':
    main()
