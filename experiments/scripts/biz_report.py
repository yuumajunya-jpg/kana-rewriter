"""Evaluate only the six preselected groups; no template-specific metrics."""
import json
from os.path import commonprefix
from pathlib import Path


def summarize():
    res = json.loads(Path('build/biz-results.json').read_bytes())
    groups = res['groups']
    assert groups==json.loads(Path('build/biz.json').read_bytes())['test']
    scores = {}
    for name,out in res['outputs'].items():
        assert len(out)==sum(map(len,groups.values()))==120
        it = iter(out)
        scores[name] = {k:[len(commonprefix([next(it),ref.rstrip('。')])) for _,ref in group]
                        for k,group in groups.items()}
        totals = sum(scores[name].values(),[])
        print(name,{k:sum(v) for k,v in scores[name].items()},'total',sum(totals),
              'hits',sum(v>0 for v in totals),'6+',sum(v>=6 for v in totals))
    for name in ('public','office'):
        diff = [x-y for k in groups for x,y in zip(scores[name][k],scores['scale'][k])]
        print(name,'wins/losses/ties',sum(x>0 for x in diff),sum(x<0 for x in diff),diff.count(0))


if __name__=='__main__':
    summarize()
