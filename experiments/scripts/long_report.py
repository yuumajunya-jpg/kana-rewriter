from scripts.infer_report import load, commonprefix, paired, Path, json


def summarize():
    results = json.loads(Path('build/long-results.json').read_bytes())
    cases = load('cases')
    for idx,n in enumerate((128,512)):
        scores = {}
        for name in ('scale','short','long'):
            answers = [a[0] for a in load(f'{n}-1')] if name=='scale' else results[name][idx]
            assert len(answers)==len(cases)==192
            v = [len(commonprefix([answer,b])) for answer,(_,b) in zip(answers,cases)]
            print(n,name,sum(v),[sum(v[i:i+64]) for i in range(0,192,64)],sum(x>=6 for x in v))
            scores[name] = v
        for name in ('scale','short'):
            print('long vs',name,paired(scores['long'],scores[name]))


if __name__=='__main__':
    summarize()
