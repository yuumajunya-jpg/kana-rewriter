"""Time first response when typing past the left-context cap or backspacing."""
from scripts.benchmark_qwen_caret import cases, Config, load_predictor
from kana_rewriter.completion import PromptWindow
from threading import Event
from time import perf_counter
import numpy as np
from pathlib import Path
import json, random


def main():
    model=load_predictor(Config.load('config.qwen-onnx.toml'))
    cancel=Event()
    prompts=[s for i,s,_ in cases(92) if i%8==0 and len(s)==92]
    sample=random.Random(31).sample(prompts,6)
    modes=['fixed80','fixed24','anchor']
    data=[]
    for i,text in enumerate(sample):
        for mode in modes[i%3:]+modes[:i%3]:
            model.states.clear()
            window=PromptWindow()
            for j,end in enumerate([*range(80,93),*range(91,85,-1)]):
                left=text[end-80:end]
                prompt=window.select(i,left) if mode=='anchor' else left[-int(mode[5:]):]
                t=perf_counter()
                head=next(model.generate(prompt,cancel),None)
                ms=(perf_counter()-t)*1000
                if j:
                    data.append((mode,'type' if j<=12 else 'delete',i,j,ms,head))
        print('mail',i+1,flush=True)
    Path('build/q08/typing.json').write_text(json.dumps(data),'utf8')
    for mode in modes:
        for action in ['type','delete']:
            rows=[x[4] for x in data if x[0]==mode and x[1]==action]
            print(mode,action,len(rows),np.percentile(rows,[50,90]).round(1))


if __name__=='__main__':
    main()
