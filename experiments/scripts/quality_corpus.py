"""Additional contiguous passages from the tail of the pinned Magpie snapshot."""
def new_data():
    rng = random.Random(252)
    seen = {s for a,b in train_pairs+extra_dev for s in (a,b)}
    data, test = [], []
    with open(source,encoding='utf8') as f:
        lines = f.readlines()
    # Exclude every dialogue before the former extraction cutoff.
    last = 0
    known = set(train_pairs)
    for i,line in enumerate(lines):
        for msg in json.loads(line)['conversations']:
            parts = re.split('(?<=。)', msg['content'])
            if any((a.strip().split('\n')[-1],b.strip()) in known for a,b in zip(parts,parts[1:])):
                last = i
                break
    print('tail',last,len(lines),flush=True)
    for line in lines[last+1:]:
        found = False
        for msg in json.loads(line)['conversations']:
            parts = re.split('(?<=。)', msg['content'])
            for a,b in zip(parts,parts[1:]):
                a,b = a.strip().split('\n')[-1],b.strip()
                if not (12<=len(a)<=80 and 16<=len(b)<=70 and b.endswith('。')):
                    continue
                if a in seen or b in seen or BAD.search(a+b) or '\n' in b or not POLITE.search(b[-9:]):
                    continue
                if len(test)<96:
                    pos = 0 if len(test)%2==0 else b.find('、')+1
                    if len(test)%2 and not 0<pos<len(b)-8:
                        continue
                    test.append((a+b[:pos],b[pos:]))
                else:
                    data.append((a,b))
                seen.update([a,b])
                found = True
                break
            if found:
                break
        if len(data)>=16000:
            break
    print('fresh',len(test),len(data),flush=True)
    assert len(test)==96
    json.dump(test,open('/content/quality-fresh.json','w'),ensure_ascii=False)
    return data


fresh = new_data()
# Reconstruct the earlier sampling pool and remove every old training pair.
used = set(train_pairs)
reserved = {s for a,b in json.load(open('/content/quality-fresh.json')) for s in (a,b)}
pool = []
with open(source,encoding='utf8') as f:
    for i,line in enumerate(f):
        if i>=132113:
            break
        for msg in json.loads(line)['conversations']:
            parts = re.split('(?<=。)',msg['content'])
            for a,b in zip(parts,parts[1:]):
                a,b = a.strip().split('\n')[-1],b.strip()
                if (12<=len(a)<=80 and 16<=len(b)<=70 and b.endswith('。') and (a,b) not in used
                        and not BAD.search(a+b) and '\n' not in b and POLITE.search(b[-9:])
                        and a not in reserved and b not in reserved and i>1000):
                    pool.append((a,b))
                    break
random.Random(721).shuffle(pool)
fresh = list(dict.fromkeys(pool))[:32000]
print('pool',len(fresh),flush=True)
