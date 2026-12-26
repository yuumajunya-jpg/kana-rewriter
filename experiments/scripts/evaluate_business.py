"""Evaluate selected business adapters and GPT-2 on identical CPU prompts."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from kana_rewriter.completion import separate_punctuation
from scripts.benchmark_completion import cases
from scripts.benchmark_llmjp_onnx import Predictor, blocks, percentile
from scripts.benchmark_context import PrefixCache, predict, window_start
from scripts.evaluate_context_lora import measure
from scripts.report_context_lora import interval


def business_groups(data):
    offsets = data['offsets']
    texts = data['texts']
    if offsets != [9,6,3] or len(texts) != 60 or len(data['details']) != 48:
        raise ValueError('Expected Colab business evaluation version 1')
    prompts = [(s[:-d],s[-d:]) for s in texts for d in offsets]
    yield 'business', prompts
    extra = Path('tests/completion_business_extra.txt').read_text('utf-8-sig').splitlines()
    if len(extra) != 30 or set(extra).intersection(texts):
        raise ValueError('Expected 30 separate follow-up texts')
    yield 'extra', [(s[:-d],s[-d:]) for s in extra for d in offsets]
    for i, label in enumerate(('external','internal','orders')):
        yield label, prompts[i*36:(i+1)*36]+prompts[108+i*24:108+(i+1)*24]
    for i in (0,1):
        # The label in Colab includes the polite ending. Score just the field.
        yield 'field'+str(i), [(a,b.removesuffix('です。')) for a,b in data['details'][i::2]]
    for name in ('completion_transfer','repetition_stress','repetition_intent'):
        yield name, [(a+b,c) for a,b,c in cases([Path('tests',name+'.txt')],None)]


def continuous(model, texts, cached=True):
    # Roll forward two characters at a time. GPT-2 caches its initial stable
    # context. LLM-jp reuses all matching input tokens from the preceding step.
    rows = []
    for s in texts:
        start = None
        for end in range(max(1,len(s)-20),len(s),2):
            new = window_start(start,end,32,64)
            if new != start:
                cache = PrefixCache()
                stable = s[new:end]
            start = new
            prompt = s[start:end]
            if not cached:
                parts,first,total = predict(model,prompt,None)
            elif model.rinna:
                t = perf_counter()
                stream = blocks(model.rinna.generate(prompt,model.cancel,stable))
                head = next(stream,'')
                first = (perf_counter()-t)*1000
                parts = [head,*stream] if head else []
                total = (perf_counter()-t)*1000
            else:
                parts,first,total = predict(model,prompt,cache)
            best = max(len(c) for n in (0,1,2,3,4,len(parts))
                       if s[end:].startswith(c:=''.join(parts[:n])))
            rows.append(dict(first=first,total=total,best=best,parts=parts))
    return dict(n=len(rows),chars=sum(r['best'] for r in rows),hits=sum(r['best']>0 for r in rows),
                first=percentile([r['first'] for r in rows]),total=percentile([r['total'] for r in rows]))


def selection(rows, prompts):
    scores = []
    for r,(_,ref) in zip(rows,prompts,strict=True):
        p = separate_punctuation(r['parts'])
        scores.append(max(len(c) for n in (0,1,2,3,4,len(p)) if ref.startswith(c:=''.join(p[:n]))))
    return dict(split_chars=sum(scores),split_hits=sum(s>0 for s in scores),
                exact=sum(r['best']==len(b) for r,(_,b) in zip(rows,prompts,strict=True)),
                by_remaining={d:sum(r['best'] for r,(_,b) in zip(rows,prompts) if len(b)==d)
                              for d in (9,6,3)})


def run(data,graphs):
    groups = dict(business_groups(data))
    output = {}
    baseline = None
    for graph in graphs:
        model = Predictor(graph,2)
        measure(model,groups['business'][:4])
        report = {}
        for name, prompts in groups.items():
            rows = measure(model,prompts)
            summary = dict(n=len(rows),chars=sum(r['best'] for r in rows),
                           hits=sum(r['best']>0 for r in rows),shown=sum(bool(r['parts']) for r in rows),
                           repeats=sum(r['repeats'] for r in rows),full=sum(r['starts'] for r in rows),
                           first_ms=round(median(r['first'] for r in rows),2),
                           total_ms=round(median(r['total'] for r in rows),2))
            if name=='business':
                scores = [sum(r['best'] for r in rows[j:j+3]) for j in range(0,len(rows),3)]
                if baseline is None:
                    baseline = scores
                summary['delta_interval'] = interval([x-y for x,y in zip(scores,baseline,strict=True)])
            print(graph,name,summary,flush=True)
            report[name] = dict(summary=summary,rows=rows)
        aggregate = report['business']['rows']+report['extra']['rows']
        scores = [sum(r['best'] for r in aggregate[j:j+3]) for j in range(0,len(aggregate),3)]
        if not output:
            base90 = scores
        report['all90'] = dict(chars=sum(scores),hits=sum(r['best']>0 for r in aggregate),
                              **selection(aggregate,groups['business']+groups['extra']),
                              delta_interval=interval([x-y for x,y in zip(scores,base90,strict=True)]))
        report['continuous'] = continuous(model, data['texts'][36:])
        report['uncached'] = continuous(model, data['texts'][36:], cached=False)
        print(graph,'all90',report['all90'],'continuous',report['continuous'],flush=True)
        output[str(graph)] = report
        del model
    return output


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('data',type=Path)
    p.add_argument('graphs',type=Path,nargs='+')
    p.add_argument('--report',type=Path,default=Path('build/business-results.json'))
    args = p.parse_args()
    result = run(json.loads(args.data.read_text('utf8')),args.graphs)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
