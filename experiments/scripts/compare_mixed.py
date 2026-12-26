"""Compare A/F and optional shared-prefix decoding on identical predictions."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from kana_rewriter.completion import separate_punctuation as separate

from scripts.benchmark_context import PrefixCache, Predictor, repeat_flag, window_start
from scripts.benchmark_llmjp_onnx import blocks
from scripts.evaluate_context_lora import datasets
from scripts.evaluate_llmjp_onnx import corpus_rows
from scripts.report_context_lora import interval
from scripts.train_context_lora import ROOT


def common(weights, token, threshold=.25):
    """Require absolute probability mass. Top 32 gives a conservative lower bound."""
    scores = Counter()
    total = float(weights.sum())
    for i in np.argpartition(weights, -32)[-32:]:
        piece = token(int(i))
        if not piece or piece.startswith(('<','▁')) or not piece.isprintable():
            continue
        for n in range(1,min(5,len(piece))+1):
            scores[piece[:n]] += float(weights[i])
    if not scores:
        return ''
    first = max((s for s in scores if len(s)==1), key=scores.get)
    return max((s for s,p in scores.items() if p>=threshold*total and s.startswith(first)),
               key=lambda s:(len(s),scores[s]), default='')


def metrics(prompt,ref,parts):
    text = ''.join(parts)
    best = max(len(s) for n in (0,1,2,3,4,len(parts)) if ref.startswith(s:=''.join(parts[:n])))
    return [best,int(best>0),int(bool(text)),int(repeat_flag(prompt,text,ref)),int(text.startswith(ref))]


def compare(model, prompt, ref, cache):
    extra = []
    def append(weights):
        extra.append(common(weights,model.tok.id_to_token))
    parts = list(blocks(model.steps(prompt,prefix_cache=cache,fallback=append)))
    expanded = parts
    if extra and extra[0] and len(parts)<4:
        text = ''.join(parts)
        expanded = parts+list(blocks([extra[0]],max_chars=16-len(text)))
    return [metrics(prompt,ref,p) for p in (parts,separate(parts),expanded,separate(expanded))]


def run(mode, groups):
    path = Path('models/onnx-llmjp-extended') if mode=='A' else ROOT/mode
    model = Predictor(path/'smooth.onnx',2)
    results = {}
    for name, rows in groups.items():
        if name=='kv':
            output = []
            for text in rows:
                cache = PrefixCache()
                start = None
                for end in range(len(text)-40,len(text),2):
                    start = window_start(start,end,32,64)
                    output.append(compare(model,text[start:end],text[end:],cache))
        else:
            output = [compare(model,a,b,None) for a,b in rows]
        results[name] = output
        print(mode,name,np.sum(output,axis=0).tolist(),flush=True)
    return results


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--fresh',action='store_true')
    args = parser.parse_args()
    if args.fresh:
        groups = {'fresh':corpus_rows(Path('models'),partition='fresh')}
        assert len(groups['fresh'])==2048
    else:
        groups = dict(datasets())
        groups['kv'] = [s for s in Path('tests/completion_context.txt').read_text('utf-8-sig').splitlines()
                        if s and not s.startswith('[')]
    for mode in 'AF':
        results = run(mode,groups)
        tag = 'fresh' if args.fresh else 'dev'
        (ROOT/(mode+'-'+tag+'.json')).write_text(json.dumps(results),encoding='utf8')
        if mode=='A':
            baseline = results
        if args.fresh:
            for i in range(4):
                delta = np.array(results['fresh'])[:,i,0]-np.array(baseline['fresh'])[:,0,0]
                print(mode,i,delta.sum(),interval(delta),flush=True)
