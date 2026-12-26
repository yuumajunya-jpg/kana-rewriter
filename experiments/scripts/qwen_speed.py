"""Compare deployed predictions with and without recurrent state reuse."""
from dataclasses import replace
from pathlib import Path
from statistics import median
import json
import sys
from scripts.benchmark_mail import Config, load_predictor, evaluate, lines


def run(config, adapter=None):
    cfg=Config.load(config)
    if adapter:
        cfg=replace(cfg,completion_lora_path=adapter)
    cases=[('',s[:-d],s[-d:]) for s in list(lines('tests/mail_scale_holdout.txt'))[::5]
           for d in range(10,2,-1)]
    result=[]
    for reuse in [False,True]:
        c=replace(cfg,completion_context_kv=reuse)
        model=load_predictor(c)
        evaluate(model,[('', 'ご連絡いただき','ありがとうございます。')],c)
        rows=evaluate(model,cases,c)
        model.llm.close()
        print(config,reuse,'first',median(x['first'] for x in rows[::8]),
              'next',median(x['first'] for i,x in enumerate(rows) if i%8),
              'selectable',sum(x['best'] for x in rows),flush=True)
        result.append(rows)
    print('same',sum(x['text']==y['text'] for x,y in zip(*result)),flush=True)
    Path('build',Path(adapter or config).stem+'-timings.json').write_text(json.dumps(result,ensure_ascii=False),'utf8')


if __name__=='__main__':
    run(*sys.argv[1:])
