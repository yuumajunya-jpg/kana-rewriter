"""Measure the effect of the same partial-token extension and thresholds on CPU."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from kana_rewriter.completion import Rinna
from scripts.benchmark_llmjp_onnx import Predictor
from scripts.evaluate_business import business_groups, continuous, measure, selection
from scripts.report_context_lora import interval
from scripts.prepare_business_onnx import bundle_tokenizer


def shared_decoder(path):
    if path.name=='rinna.onnx':
        return Predictor(path,2)
    # Both exports use ids, positions and a packed K/V per layer.
    if path.name not in ('smooth.onnx','w4.onnx','w4a8.onnx'):
        raise ValueError('Expected a kana LLM-jp export')
    from types import SimpleNamespace
    from threading import Event
    with TemporaryDirectory() as folder:
        bundle_tokenizer(path.parent,Path(folder))
        engine = Rinna(folder,2,str(path),.15)
    adapter = SimpleNamespace(rinna=engine,cancel=Event())
    adapter.steps = lambda prompt,prefix_cache=None: engine.generate(prompt,adapter.cancel)
    return adapter


def main(args):
    data=json.loads(args.data.read_text('utf8'))
    groups=dict(business_groups(data))
    prompts=groups['business']+groups['extra']
    out={}
    for path in args.graphs:
        model=shared_decoder(path)
        prefixes=model.rinna.tokenizer.prefixes
        measure(model,prompts[:3])
        for mode in args.modes:
            extend=mode!='plain'
            model.rinna.tokenizer.prefixes=prefixes if extend else {}
            model.rinna.min_probability={'plain':.15,'extend':.15,'loose':.08,'strict':.25}[mode]
            rows=measure(model,prompts)
            scores=[sum(r['best'] for r in rows[j:j+3]) for j in range(0,len(rows),3)]
            fields=[sum(r['starts'] for r in measure(model,groups['field'+str(i)])) for i in range(2)]
            stress=sum(r['repeats'] for r in measure(model,groups['repetition_stress']))
            intended=sum(r['starts'] for r in measure(model,groups['repetition_intent']))
            transfer=measure(model,groups['completion_transfer'])
            replay=continuous(model,data['texts'][36:])
            name=path.parent.name+('-'+path.stem if path.stem.startswith('w4') else '')+'-'+mode
            if not out:
                ref=scores
            summary=dict(chars=sum(scores),extra=sum(scores[60:]),hits=sum(r['best']>0 for r in rows),
                         shown=sum(bool(r['parts']) for r in rows),fields=fields,stress=stress,intent=intended,
                         transfer=sum(r['best'] for r in transfer),
                         **selection(rows,prompts),continuous=replay,
                         interval=interval([x-y for x,y in zip(scores,ref,strict=True)]))
            print(name,summary,flush=True)
            out[name]=dict(summary=summary,rows=rows)
            args.report.parent.mkdir(parents=True,exist_ok=True)
            args.report.write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
        del model


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('graphs',type=Path,nargs='+')
    p.add_argument('--data',type=Path,default=Path('models/adapters/kana-business-H/business.json'))
    p.add_argument('--modes',nargs='+',choices=['extend','plain','loose','strict'],default=['extend','plain'])
    p.add_argument('--report',type=Path,default=Path('build/decoding-results.json'))
    main(p.parse_args())
