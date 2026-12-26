"""Paired model comparison on the two historical groups and the blind 40."""
import json
from pathlib import Path

from scripts.eval_june import summarize
from scripts.report_june import interval


def results(stem, name):
    return json.loads(Path('build', stem+'-'+name+'.json').read_text('utf8'))


def report(name):
    models = ('config.onnx-business-k','config.june-avg','config.scale','config.half')
    runs = [results(stem, name) for stem in models]
    for stem, rows in zip(models, runs):
        print(name, stem, summarize(rows))
    for stem, before in zip(models[:2],runs[:2]):
        for variant,after in zip(models[2:],runs[2:]):
            print(variant,'delta vs',stem,interval(before,after,name))
    if name != 'new':
        return
    out = ['# 新規業務文40文での予測比較', '',
           '括弧内は1回の選択で採用できる正解の文字数。候補が空の場合は0。', '']
    for i, rows in enumerate(zip(*runs,strict=True)):
        if i%40==0:
            group = ['顧客・取引先','社内','技術','報告・調整'][i//40]
            print(group, [sum(r['best'] for r in run[i:i+40]) for run in runs])
            out.extend(['','## '+group,'','|入力|正解|150M K|前回平均版|10万文版|統合版|','|---|---|---|---|---|---|'])
        row = [rows[0]['prompt'],rows[0]['ref']]
        row.extend(r['text']+' ('+str(r['best'])+')' for r in rows)
        out.append('|'+'|'.join(row)+'|')
    Path('build/scale-examples.md').write_text('\n'.join(out),'utf8')


if __name__=='__main__':
    for name in ('new','local','pfn'):
        report(name)
