"""Paired cluster bootstrap on saved evaluation runs, no further inference."""
import argparse
import json
from pathlib import Path
import random
from scripts.eval_june import summarize


def interval(a,b,name):
    assert [(r['prompt'],r['ref']) for r in a] == [(r['prompt'],r['ref']) for r in b]
    delta = [y['best']-x['best'] for x,y in zip(a,b)]
    if name=='local':
        groups = [sum(delta[i*4:i*4+4])+sum(delta[144+2*i:146+2*i]) for i in range(36)]
    elif name=='new':
        groups = [sum(delta[i:i+4]) for i in range(0,len(delta),4)]
    else:
        groups = [sum(delta[i:i+8]) for i in range(0,len(delta),8)]
    rng=random.Random(604)
    boot=sorted(sum(rng.choices(groups,k=len(groups))) for _ in range(10000))
    return sum(delta),boot[250],boot[9749]


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('config',default='config.june',nargs='?')
    args=p.parse_args()
    for name in ('local','pfn'):
        a,b=[json.loads(Path('build',stem+'-'+name+'.json').read_text('utf8'))
             for stem in ('config.onnx-business-k',args.config)]
        print(name,interval(a,b,name))
        for rows in (a,b):
            print(summarize(rows))
        if name=='local':
            for i,j in zip(a,b):
                if abs(j['best']-i['best'])>=6:
                    print(i['prompt'],i['ref'],i['text'],j['text'])
