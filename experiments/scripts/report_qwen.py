"""Compare selectable prefixes. A single mail or sentence is a bootstrap cluster."""
import json
from pathlib import Path
from scripts.eval_june import summarize
from scripts.report_june import interval
import sys


def report(candidate):
    out=['# 業務文の続き予測','', '括弧内は1操作で採用できる正解文字数。','']
    totals=[0,0]
    for group in ('new','local','pfn'):
        runs=[json.loads(Path('build',stem+'-'+group+'.json').read_text('utf8'))
              for stem in ('config.june-avg',candidate)]
        print(group,interval(*runs,group))
        for idx,rows in enumerate(runs):
            totals[idx]+=sum(r['best'] for r in rows)
            print(summarize(rows),summarize(rows[144:] if group=='local' else rows[3::4])['selectable'])
        if group!='new':
            continue
        out.extend(['|入力|正解|LFM 6月平均版|Qwen|','|---|---|---|---|'])
        for a,b in zip(*runs):
            out.append(f"|{a['prompt']}|{a['ref']}|{a['text']} ({a['best']})|{b['text']} ({b['best']})|")
    Path('build',candidate+'-examples.md').write_text('\n'.join(out),'utf8')
    print(totals)


if __name__=='__main__':
    report(sys.argv[1])
