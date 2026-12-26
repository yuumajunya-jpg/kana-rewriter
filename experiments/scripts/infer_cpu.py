"""CPU time for greedy and batched width-three beam decoding with shared prompt KV."""
import ctypes
import json
from pathlib import Path
from time import perf_counter
import llama_cpp as lc
import numpy as np


def trial(m, ctx, batch, prompt, width):
    ids = m.tokenize(prompt.encode())
    mem = lc.llama_get_memory(ctx)
    lc.llama_memory_clear(mem, True)

    def run(tokens, start, parallel=False):
        batch.n_tokens = len(tokens)
        for i,token in enumerate(tokens):
            batch.token[i] = token
            batch.pos[i] = start if parallel else start+i
            batch.n_seq_id[i] = 1
            batch.seq_id[i][0] = i if parallel else 0
            batch.logits[i] = parallel or i==len(tokens)-1
        if lc.llama_decode(ctx,batch):
            raise RuntimeError('decode failed')
        lc.llama_synchronize(ctx)

    t = perf_counter()
    run(ids[:-2],0)
    start = perf_counter()
    run(ids[-2:],len(ids)-2)
    beams = [(0., [])]
    finished = []
    for step in range(24):
        pool = []
        for i,(score,path) in enumerate(beams):
            arr = np.ctypeslib.as_array(lc.llama_get_logits_ith(ctx,i if step else -1),(m.n_vocab(),))
            logp = arr-arr.max()
            logp -= np.log(np.exp(logp).sum())
            for token in np.argpartition(-logp,2*width)[:2*width]:
                pool.append((score+float(logp[token]),i,path+[int(token)]))
        live = []
        for rank,(score,parent,path) in enumerate(sorted(pool,reverse=True)):
            if path[-1] in (1,396,220):
                if rank<width:
                    finished.append((score/len(path),path[:-1]))
            else:
                live.append((score,parent,path))
            if len(live)==width:
                break
        if width==1 and finished:
            break
        if step==23:
            finished.extend((s/len(p),p) for s,_,p in live)
            break
        if len(finished)>=width and sorted(finished,reverse=True)[width-1][0]>=live[0][0]/(step+1):
            break
        for j,(_,parent,_) in enumerate(live):
            lc.llama_memory_seq_cp(mem,parent,3+j,0,-1)
        for j in range(width):
            lc.llama_memory_seq_rm(mem,j,0,-1)
            lc.llama_memory_seq_cp(mem,3+j,j,0,-1)
            lc.llama_memory_seq_rm(mem,3+j,0,-1)
        run([p[-1] for _,_,p in live],len(ids)+step,True)
        beams = [(s,p) for s,_,p in live]
    return dict(tokens=len(ids),pre=round((start-t)*1000),ms=round((perf_counter()-start)*1000),
                steps=step+1, text=m.detokenize(max(finished)[1]).decode(errors='ignore'))


if __name__=='__main__':
    cases = json.loads(Path('build/infer-cases.json').read_bytes())
    m = lc.Llama(model_path='models/minicpm5-ja-q4.gguf',lora_path='models/mini-scale.gguf',
                 n_threads=4,n_threads_batch=4,n_ctx=2048,n_batch=1024,verbose=False)
    cfg = m.context_params
    cfg.n_seq_max = 6
    cfg.kv_unified = True
    ctx = lc.llama_init_from_model(m._model.model,cfg)
    if not ctx:
        raise RuntimeError('context')
    batch = lc.llama_batch_init(1024,0,1)
    try:
        adapters = (lc.llama_adapter_lora_p_ctypes*1)(m._lora_adapter)
        if lc.llama_set_adapters_lora(ctx,adapters,1,(ctypes.c_float*1)(1.0)):
            raise RuntimeError('adapter')
        with open('build/infer-cpu.jsonl','w',encoding='utf8') as out:
            for i in (0,64,128,1,65,129):
                for n in (32,128,512):
                    for w in (1,3) if n==128 else (1,):
                        row = trial(m,ctx,batch,cases[i][0][-n:],w)
                        print(json.dumps(dict(i=i,n=n,w=w,**row),ensure_ascii=False),file=out,flush=True)
    finally:
        lc.llama_batch_free(batch)
        lc.llama_free(ctx)
