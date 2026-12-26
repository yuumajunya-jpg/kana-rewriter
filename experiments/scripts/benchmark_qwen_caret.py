"""Compare Qwen caret context lengths on held-out PFN mail, without prefix reuse."""
import json
import random
from pathlib import Path
from threading import Event
import numpy as np
from scripts.june_data import points, split_mail
from scripts.benchmark_mail import Config, load_predictor, evaluate
from kana_rewriter.completion import left_context


def cases(max_chars=80):
    path = Path('models/pfnet-mail.jsonl')
    test = split_mail(path)[0]
    mails = [json.loads(line)['gold_answer'] for line in path.read_bytes().splitlines()]
    random.Random(931).shuffle(mails)
    for i, (_, typed, ref) in enumerate(points(test)):
        mail = mails[450+i//8]
        pos = mail.index(typed+ref)
        yield i, left_context(mail[:pos]+typed, max_chars), ref


def main():
    cfg = Config.load('config.qwen-onnx.toml')
    model = load_predictor(cfg)
    next(model.generate('いつも大変お世話に', Event()), None)
    lengths = (16, 24, 32, 48, 80)
    rng = random.Random(504)
    rows = list(cases())
    # One near-end and one mid-sentence position per mail, using both sentences.
    sample = [row for row in rows if row[0]%8 in (row[0]//8%3,7)]
    rng.shuffle(sample)
    out = Path('build/q08/caret-context.jsonl')
    with out.open('w',encoding='utf8') as f:
        for j,(i,prompt,ref) in enumerate(sample):
            for n in rng.sample(lengths,len(lengths)):
                model.states.clear()
                text = prompt[-n:]
                r = evaluate(model, [('',text,ref)],cfg)[0]
                print(json.dumps(dict(i=i,n=n,chars=len(text),first=r['first'],best=r['best'],
                                      exact=r['best']==len(ref),shown=bool(r['text']))),file=f,flush=True)
            if j%10==9:
                print('completed',j+1,flush=True)
    report(out)


def report(path):
    data = [json.loads(s) for s in path.read_text('utf8').splitlines()]
    for n in sorted(set(r['n'] for r in data)):
        a = [r for r in data if r['n']==n]
        print(n,len(a),'p50/p90',np.percentile([r['first'] for r in a],[50,90]).round(1),
              'best',sum(r['best'] for r in a),'body',sum(r['best'] for r in a if r['i']%4==3),
              'exact',sum(r['exact'] for r in a),'shown',sum(r['shown'] for r in a))


if __name__ == '__main__':
    main()

