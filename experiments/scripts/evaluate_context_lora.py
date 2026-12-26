"""Evaluate context LoRA candidates using the same INT8 generation settings."""
import argparse
import json
import random
from pathlib import Path

from scripts.benchmark_context import Predictor, predict, repeat_flag, replay
from scripts.benchmark_completion import cases
from scripts.evaluate_llmjp_onnx import corpus_rows
from scripts.train_context_lora import ROOT, SEED, split


def datasets():
    rng = random.Random(SEED)
    long = []
    for s in split()[1]:
        cut = len(s)-rng.randint(4,12)
        long.append((s[max(0,cut-128):cut],s[cut:]))
    yield 'long', long
    for name in ('completion_transfer','repetition_stress','repetition_intent'):
        yield name, [(a+b,c) for a,b,c in cases([Path('tests',name+'.txt')],None)]
    pairs = []
    for noun in '見積書 掃除機 変換辞書 検索履歴 通知設定 会議資料 冷蔵庫 自転車 給湯器 予約画面 申請書 入力候補'.split():
        for template in ('例の{}の話に戻ります。今朝になって先方から返事が届いたので、もう一度こちらで',
                         '新しい{}について質問をいただきました。手元の資料だけではよく分からなかったので、実際に',
                         '今度の展示では{}を紹介します。当日は係の者が順番にご案内しますので、まず受付で'):
            pairs.append((template.format(noun)+noun[0],noun[1:]))
    yield 'reuse', pairs
    yield 'short', corpus_rows(Path('models'))[:512]


def measure(model, rows):
    result = []
    for a,b in rows:
        parts,first,total = predict(model,a,None)
        text = ''.join(parts)
        best = max(len(s) for n in (0,1,2,3,4,len(parts)) if b.startswith(s:=''.join(parts[:n])))
        result.append(dict(parts=parts,best=best,repeats=repeat_flag(a,text,b),
                           starts=text.startswith(b),first=first,total=total))
    return result


def evaluate(mode, data, passages, holdout=False):
    path = Path('models/onnx-llmjp-extended') if mode=='A' else ROOT/mode
    model = Predictor(path/'smooth.onnx',2)
    results = {name:measure(model,rows) for name,rows in data.items()}
    if holdout:
        rows = results['holdout']
        print(mode,len(rows),sum(r['best'] for r in rows),sum(bool(r['best']) for r in rows),
              sum(r['repeats'] for r in rows),flush=True)
        (ROOT/(mode+'-holdout.json')).write_text(json.dumps(rows,ensure_ascii=False),encoding='utf8')
        return
    results['kv'] = [r for t in passages for r in replay(model,t,32,64,True)]
    unstable = 0
    comparable = 0
    for i,r in enumerate(results['kv']):
        if i%20:
            prior = ''.join(results['kv'][i-1]['parts'])
            cut = -40+2*(i%20)
            if len(prior)>2 and prior[:2]==passages[i//20][cut-2:cut]:
                comparable += 1
                unstable += not ''.join(r['parts']).startswith(prior[2:])
    print(mode,'changed',unstable,comparable)
    for name, rows in results.items():
        print(mode,name,len(rows),sum(r['best'] for r in rows),sum(bool(r['best']) for r in rows),
              sum(r['repeats'] for r in rows),sum(r.get('starts',False) for r in rows),flush=True)
    (ROOT/(mode+'.json')).write_text(json.dumps(results,ensure_ascii=False),encoding='utf8')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--modes',default='ABCDE')
    p.add_argument('--holdout',action='store_true')
    args = p.parse_args()
    ROOT.mkdir(parents=True,exist_ok=True)
    passages = [s for s in Path('tests/completion_context.txt').read_text('utf-8-sig').splitlines()
                if s and not s.startswith('[')]
    data = {'holdout':corpus_rows(Path('models'))[512:]} if args.holdout else dict(datasets())
    for mode in args.modes:
        evaluate(mode,data,passages,args.holdout)
