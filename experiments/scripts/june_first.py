"""Time first token only for both engines, including embedding lookup."""
import json
from time import perf_counter
from pathlib import Path
import numpy as np
import onnxruntime as ort
import llama_cpp as lc
from scripts.benchmark_mail import load_predictor, Config
from dataclasses import replace

cfg = Config.load('config.june-avg.toml')
rows = json.loads(Path('build/speed-base.json').read_text('utf8'))[0]
opts = ort.SessionOptions()
opts.intra_op_num_threads = 4
sess = ort.InferenceSession('build/june.onnx',opts,providers=['CPUExecutionProvider'])
emb = np.load('build/june-emb.npy',mmap_mode='r')
freq = 1000000.**(-np.arange(32,dtype='f')/32)
phase = np.arange(256,dtype='f')[:,None,None]*np.tile(freq,2)
cs,sn = np.cos(phase),np.sin(phase)
mask = np.triu(np.full((256,256),-1e9,'f'),1)
data = {}
for mode in ['base','fused','ort']:
    m = load_predictor(replace(cfg,completion_model_path='build/june-fused.gguf',completion_lora_path='') if mode=='fused' else cfg).llm
    results = []
    for r in rows[:2]+rows:
        start = perf_counter()
        ids = m.tokenize(r['prompt'].encode(),add_bos=True,special=False)
        n = len(ids)
        if mode=='ort':
            logits = sess.run(None,dict(x=emb[ids],cos=cs[:n],sin=sn[:n],mask=mask[:n,:n]))[0][0]
        else:
            m.reset()
            m.eval(ids)
            logits = np.ctypeslib.as_array(lc.llama_get_logits_ith(m.ctx,-1),(m.n_vocab(),))
        tok = int(logits.argmax())
        results.append([tok,1000*(perf_counter()-start)])
    m.close()
    data[mode] = results[2:]
    print(mode,np.median([v for k,v in results[2:]]),[sum(a[0]==b[0] for a,b in zip(data[mode],prev)) for prev in data.values()],flush=True)
    Path('build/june-first.json').write_text(json.dumps(data))
