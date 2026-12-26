"""Benchmark the ORT CPU graph with the same GGUF tokenizer, prompts and selection policy."""
from collections import deque
import json
from statistics import median
import sys
from time import perf_counter
import gguf
import numpy as np
import onnxruntime as ort
from llama_cpp import Llama
from scripts.qwen_ort_pack import cfg,root
from scripts.benchmark_mail import evaluate,lines


class Onnx:
    def __init__(self):
        self.tokenizer=Llama(model_path=cfg.completion_model_path,vocab_only=True,verbose=False)
        self.emb=next(t for t in gguf.GGUFReader(cfg.completion_model_path).tensors if t.name=='token_embd.weight')
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=4
        self.sess=ort.InferenceSession(str(root/'model.onnx'),opts,providers=['CPUExecutionProvider'])
        self.keys=[x.name for x in self.sess.get_inputs()[4:]]
        self.initial=[np.zeros([0 if d=='past' else d for d in x.shape],'f') for x in self.sess.get_inputs()[4:]]
        phase=np.arange(256,dtype='f')[:,None,None]*np.tile(1e7**(-np.arange(32,dtype='f')/32),2)
        self.cos,self.sin=np.cos(phase),np.sin(phase)
        self.mask=np.triu(np.full((256,256),-1e9,'f'),1)
        self.states=deque(maxlen=4)
        self.reuse=True
        self.times=[]

    def step(self,ids,offset,state):
        end=offset+len(ids)
        x=gguf.dequantize(self.emb.data[ids],self.emb.tensor_type)
        feed=dict(x=x,cos=self.cos[offset:end],sin=self.sin[offset:end],mask=self.mask[offset:end,:end])
        feed.update(zip(self.keys,state,strict=True))
        logits,*state=self.sess.run(None,feed)
        return logits[0],state

    def generate(self,prompt,cancel,context=''):
        start=perf_counter()
        ids=self.tokenizer.tokenize(prompt.encode(),add_bos=True,special=False)[-240:]
        n,state=max(((len(p),s) for p,s in self.states if len(p)<len(ids) and ids[:len(p)]==p),
                    default=(0,self.initial),key=lambda x:x[0])
        logits,state=self.step(ids[n:],n,state)
        if self.reuse:
            self.states.append((ids,state))
        generated=[]
        previous=''
        for i in range(16):
            if i:
                logits,state=self.step([token],len(ids)+i-1,state)
            token=int(logits.argmax())
            if i==0:
                self.times.append((n,(perf_counter()-start)*1000,token))
            if token==self.tokenizer.token_eos() or cfg.completion_min_probability*np.exp(logits-logits[token]).sum()>1:
                return
            generated.append(token)
            try:
                text=self.tokenizer.detokenize(generated,prev_tokens=ids).decode()
            except UnicodeDecodeError as e:
                if e.reason=='unexpected end of data':
                    continue
                return
            if not text.startswith(previous) or previous==text:
                return
            yield text
            previous=text


def run():
    model=Onnx()
    for s in ['いつも大変お世話に','いつも大変お世話になって','ご連絡いただき']:
        print(s,list(model.generate(s,None)),model.times[-1],flush=True)
    if '--check' in sys.argv:
        return
    cases=[('',s[:-d],s[-d:]) for s in list(lines('tests/mail_scale_holdout.txt'))[::5] for d in range(10,2,-1)]
    for reuse in [True,False]:
        model.reuse=reuse
        model.states.clear()
        model.times.clear()
        rows=evaluate(model,cases,cfg)
        print(reuse,'first',median(x['first'] for x in rows[::8]),'next',median(x['first'] for i,x in enumerate(rows) if i%8),
              'hits',sum(n>0 for n,t,k in model.times),'chars',sum(x['best'] for x in rows),flush=True)
        (root/f'results-{reuse}.json').write_text(json.dumps([rows,model.times],ensure_ascii=False),'utf8')


if __name__=='__main__':
    run()
