"""Compare paired Windows replay files after running qwen_speed and qwen_ort_bench."""
import json
from pathlib import Path
from statistics import median
import numpy as np

root=Path('build/qwen-ort')
llama=json.loads(Path('build/config.qwen-finish-timings.json').read_text('utf8'))
runs=[]
for reuse,base in enumerate(llama):
    rows,times=json.loads((root/f'results-{bool(reuse)}.json').read_text('utf8'))
    runs.append(rows)
    assert [(r['prompt'],r['ref']) for r in base]==[(r['prompt'],r['ref']) for r in rows]
    print('reuse',bool(reuse))
    for name,data in [('llama.cpp',base),('onnxruntime',rows)]:
        add=[r['first'] for i,r in enumerate(data) if i%8]
        print(name,'initial,additional,p90,chars',median(r['first'] for r in data[::8]),median(add),np.percentile(add,90),sum(r['best'] for r in data))
    same=[i for i in range(len(rows)) if rows[i]['text']==base[i]['text']]
    print('same',len(same),'matched next', [median(data[i]['first'] for i in same if i%8) for data in [base,rows]])
    print('faster',sum(a['first']>b['first'] for i,(a,b) in enumerate(zip(base,rows)) if i%8))
    if reuse:
        print('hit',sum(t[0]>0 for t in times),'TTFT',median(t[1] for i,t in enumerate(times) if i%8))
print('ORT cache same',sum(a['text']==b['text'] for a,b in zip(*runs)))
