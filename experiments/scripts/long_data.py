"""Run after mini_setup.py. Hold out entire dialogues containing the prior evaluation."""
def split_long():
    test = json.load(open('/content/infer-cases.json'))
    assert len(test)==192 and all(len(a)==512 for a,b in test)
    tails = {a[-96:] for a,b in test}
    refs = {b for a,b in test}
    rng = random.Random(862)
    seen, matched = set(), set()
    bins = [[],[],[]]
    with open(source,encoding='utf8') as f:
        for line in f:
            texts = [m['content'] for m in json.loads(line)['conversations']]
            if max(map(len,texts),default=0)<525:
                continue
            # A match on the cursor's left suffix excludes the entire source record.
            hits = {t for t in tails if any(t in s for s in texts)}
            if hits:
                matched.update(hits)
                continue
            choices = [[],[],[]]
            for s in texts:
                for m in re.finditer('[。、はをにがで]',s):
                    i = m.end()
                    if i<512 or i+10>len(s):
                        continue
                    a = s[i-512:i]
                    b = re.split('[。\\n]',s[i:i+82],maxsplit=1)[0]
                    if not (10<=len(b)<=80) or a.count('。')<3 or BAD.search(a[-48:]+b):
                        continue
                    if b in refs or b in seen or a[-96:] in seen:
                        continue
                    choices['。、'.find(m[0])%3].append((a,b))
            valid = [i for i,x in enumerate(choices) if x]
            if valid:
                group = min(valid,key=lambda i:len(bins[i]))
                a,b = rng.choice(choices[group])
                seen.update((a[-96:],b))
                bins[group].append((a,b))
            if matched==tails and min(map(len,bins))>=1056:
                break
    print('excluded',len(matched),'available',list(map(len,bins)),flush=True)
    assert matched==tails and min(map(len,bins))>=288
    n = min(1024,(min(map(len,bins))-32)//128*128)
    train,dev = [],[]
    for g in bins:
        rng.shuffle(g)
        dev.extend(g[:32])
        train.extend(g[32:32+n])
    rng.shuffle(train)
    print('train/dev',len(train),len(dev),flush=True)
    return train,dev,test


train,dev,test = split_long()
