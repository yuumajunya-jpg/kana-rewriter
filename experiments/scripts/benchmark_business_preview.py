"""Replay the left-context and active conversion text from existing preview fixtures."""
import argparse
from pathlib import Path
from statistics import median
from threading import Event
from time import perf_counter

from kana_rewriter.core import Config
from kana_rewriter.completion import Rinna, blocks, left_context, separate_punctuation
from scripts.benchmark_completion import cases
from scripts.report_context_lora import interval


def trial(model, rows):
    scores=[]
    first=[]
    total=[]
    cancel=Event()
    for left,typed,ref in rows:
        left=left_context(left,32)
        start=perf_counter()
        stream=blocks(model.generate(left+typed,cancel,left))
        head=next(stream,'')
        first.append((perf_counter()-start)*1000)
        parts=[head,*stream] if head else []
        total.append((perf_counter()-start)*1000)
        parts=separate_punctuation(parts)
        scores.append(max(len(c) for n in (0,1,2,3,4,len(parts))
                          if ref.startswith(c:=''.join(parts[:n]))))
    return scores,round(median(first),2),round(median(total),2)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('graphs', type=Path, nargs='*')
    args = parser.parse_args()
    files=['models/completion-eval/cases-business-body.txt','models/completion-eval/cases.txt',
           'tests/completion_blind.txt','tests/completion_second.txt']
    base={}
    for config in ['config.onnx-small.toml','config.onnx-business-k.toml',*args.graphs]:
        if isinstance(config, Path):
            from scripts.compare_business_decoding import shared_decoder
            model = shared_decoder(config).rinna
        else:
            cfg=Config.load(config)
            model=Rinna(cfg.completion_model_path,2,cfg.completion_onnx_path,.15)
        for file in files:
            rows=list(cases([Path(file)],None))
            scores,first,total=trial(model,rows)
            ref=base.setdefault(file,scores)
            print(config,file,len(rows),sum(scores),sum(s>0 for s in scores),first,total,
                  interval([x-y for x,y in zip(scores,ref,strict=True)]),flush=True)
        del model
