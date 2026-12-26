"""Build train/dev/test splits for pause completion from pinned PFN mail."""
import json
import random
from pathlib import Path
from scripts.june_data import split_mail
from scripts.mail_corpus import samples


def cases(group):
    for doc, sentences in enumerate(group):
        for i, sent in enumerate(sentences):
            history = ''.join(sentences[:i])
            for k in range(len(sent)-8):
                if k == 0 or sent[k-1] == '、' or sent[k-1] in 'はがをにでもと':
                    left = (history+sent[:k])[-96:]
                    if len(left) >= 10:
                        yield doc, left, sent[k:]


def held(group, n):
    rng = random.Random(702)
    rows = list(cases(group))
    rng.shuffle(rows)
    out = []
    for mark in ('、', '。', ''):
        used = set()
        for doc, left, right in rows:
            if (left[-1] if left[-1] in '、。' else '') != mark or doc in used:
                continue
            out.append((left, right))
            used.add(doc)
            if len(used) == n:
                break
    return out


if __name__ == '__main__':
    test, dev, train = split_mail('models/pfnet-mail.jsonl')
    rng = random.Random(42)
    pool = list(cases(train))
    synth = list(samples(2400))
    rows = []
    for _ in range(6144):
        if rng.random() < .24:
            s = rng.choice(synth)
            k = rng.randint(5, len(s)-5)
            left, right = s[:k], s[k:]
        else:
            _, left, right = rng.choice(pool)
            if rng.random() < .35:
                left = left[-rng.randint(12,40):]
        rows.append((left, right))
    for key, data in [('fit', dict(train=rows, dev=held(dev,20))), ('test', held(test, 16))]:
        Path('build/lfm3-'+key+'.json').write_text(json.dumps(data,ensure_ascii=False),'utf8')
        print(key,len(data))
