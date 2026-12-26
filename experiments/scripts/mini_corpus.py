"""Run after mini_setup.py on Colab. Keep adjacent sentences in one message."""
from collections import Counter


def prepare():
    mail = json.load(open('/content/mini-mail.json'))
    rng = random.Random(517)
    seen = set()
    bins = [[],[]]
    tail = Counter()
    held = []
    dev = []
    with open(source, encoding='utf8') as f:
        for line in f:
            validation = len(held)<48 or len(dev)<96
            for msg in json.loads(line)['conversations']:
                parts = re.split('(?<=。)', msg['content'])
                for a,b in zip(parts,parts[1:]):
                    a,b = a.strip().split('\n')[-1],b.strip()
                    if not (12 <= len(a) <= 80 and 14 <= len(b) <= 72 and b.endswith('。')):
                        continue
                    if ('\n' in b or BAD.search(a+b) or not POLITE.search(b[-9:])
                            or not re.match('[ぁ-んァ-ヶ一-龥]',b)):
                        continue
                    key = re.sub('[a-zA-Z0-9、。 ]','',b)
                    if key in seen or tail[b[-12:]]>=10:
                        continue
                    seen.add(key)
                    tail[b[-12:]]+=1
                    if validation:
                        if len(held)<48:
                            pos = 0 if len(held)<24 else b.find('、')+1
                            if len(held)>=24 and not 0<pos<len(b)-8:
                                continue
                            held.append([a+b[:pos],b[pos:]])
                        elif len(dev)<96:
                            dev.append([a,b])
                        break
                    bins[int(bool(WORK.search(a+b)))].append((a,b))
                    break
            if len(bins[1])>=26000 and len(bins[0])>=8000:
                break
    print('available',list(map(len,bins)),len(held),len(dev),flush=True)
    blocked = {s for p,s in held+dev} | {p for p,s in held+dev}
    for group in bins:
        rng.shuffle(group)
    pairs = [p for g in bins[::-1] for p in g if not any(x in blocked for x in p)]
    assert len(pairs)>=24576
    train_pairs = pairs[:20000]+rng.sample(pairs[20000:],4576)
    print('work',sum(bool(WORK.search(a+b)) for a,b in train_pairs),flush=True)
    json.dump(held,open('/content/mini-held.json','w'),ensure_ascii=False)
    return train_pairs, dev, mail


train_pairs, extra_dev, mail = prepare()
