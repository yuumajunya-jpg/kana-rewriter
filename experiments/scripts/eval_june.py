"""Compare production-selectable prefixes and raw text using identical prompts."""
import argparse
import json
from pathlib import Path
from statistics import median
from kana_rewriter.completion import load_predictor
from kana_rewriter.core import Config
from scripts.benchmark_mail import evaluate, groups, lines
from scripts.june_data import split_mail, points
from os.path import commonprefix


def summarize(rows):
    raw = [len(commonprefix([r['text'], r['ref']])) for r in rows]
    return dict(n=len(rows), denominator=sum(len(r['ref']) for r in rows),
                selectable=sum(r['best'] for r in rows), raw=sum(raw),
                hits=sum(r['best']>0 for r in rows), shown=sum(bool(r['text']) for r in rows),
                exact=sum(r['best']==len(r['ref']) for r in rows),
                first_ms=round(median(r['first'] for r in rows),1))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('config')
    p.add_argument('--sets',nargs='+',default=['local','pfn'])
    args = p.parse_args()
    sets = {'local':sum(dict(groups(True)).values(), [])}
    if 'new' in args.sets:
        sets['new'] = [('',s[:-d],s[-d:]) for s in lines('tests/mail_scale_holdout.txt')
                       for d in (9,5,3,len(s)//2)]
    if set(args.sets) - {'local','new'}:
        test, dev, _ = split_mail('models/pfnet-mail.jsonl')
        sets.update(pfn=list(points(test)), dev=list(points(dev)), pilot=list(points(dev))[:64])
    Path('build').mkdir(exist_ok=True)
    cfg=Config.load(args.config)
    model=load_predictor(cfg)
    for name in args.sets:
        data=evaluate(model, sets[name], cfg)
        Path('build',Path(args.config).stem+'-'+name+'.json').write_text(json.dumps(data,ensure_ascii=False),'utf8')
        print(name,summarize(data),flush=True)
        if name=='local':
            print('end', summarize(data[:144]), 'body', summarize(data[144:]),flush=True)
        else:
            print('body',summarize(data[3::4]),flush=True)


if __name__ == '__main__':
    main()
