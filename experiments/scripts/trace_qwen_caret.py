"""Trace strict Qwen prefix reuse in committed text, independent of inference speed."""
from collections import deque
from tokenizers import Tokenizer
from scripts.benchmark_qwen_caret import cases
import numpy as np


def trace(tok, limit, anchor, action):
    hits = []
    work = []
    for i,text,_ in cases(96):
        if i%4 or len(text)<96:
            continue
        history = deque(maxlen=4)
        recent = deque(maxlen=16)
        seq = list(range(80,97))
        if action=='delete':
            seq += list(range(95,79,-1))
        elif action=='move':
            seq = [80,86,73,91,96,89,95,84,96,89,95,84]
        start = 0
        for step,end in enumerate(seq):
            if not anchor or not step or end < start+24 or end-start>limit or abs(end-seq[step-1])!=1:
                start=max(0,end-(24 if anchor else limit))
            prompt=text[start:end]
            ids=tok.encode(prompt,add_special_tokens=False).ids
            match=max((len(p) for p in history if len(p)<len(ids) and p==ids[:len(p)]),default=0)
            if (action=='delete' and step>=17) or (action!='delete' and step):
                hits.append([bool(match),prompt in recent])
                work.append(len(ids)-match)
            history.append(ids)
            recent.append(prompt)
    print(action,limit,anchor,'prefix hit %, potential result hits %',np.round(np.mean(hits,0)*100,1),
          'tokens p50/p90',np.percentile(work,[50,90]))


if __name__=='__main__':
    tok=Tokenizer.from_file('build/q08/tokenizer.json')
    for action in ['append','delete','move']:
        for n,anchor in [(80,False),(32,False),(32,True)]:
            trace(tok,n,anchor,action)

