"""Colab inference only. Run after mini_setup.py and mini_corpus.py."""
import numpy as np


def long_cases():
    blocked = {s for pair in train_pairs+extra_dev for s in pair}
    groups = [[],[],[]]
    rng = random.Random(563)
    seen = set()
    with open(source,encoding='utf8') as f:
        for line in f:
            messages = [m['content'] for m in json.loads(line)['conversations']]
            if any(s.strip().split('\n')[-1] in blocked or s.strip() in blocked
                   for msg in messages for s in re.split('(?<=。)',msg)):
                continue
            choices = []
            for msg in messages:
                if len(msg)<530:
                    continue
                for m in re.finditer(r'[。、はをにがで]',msg):
                    pos = m.end()
                    if pos<512:
                        continue
                    ref = re.split(r'[。\n]',msg[pos:],1)[0]
                    if not 10<=len(ref)<=80 or BAD.search(ref) or ref in seen:
                        continue
                    left = msg[pos-512:pos]
                    if left.count('。')<3 or BAD.search(left[-48:]):
                        continue
                    group = '。、'.find(m[0])%3
                    if len(groups[group])<64:
                        choices.append((group,left,ref))
            if choices:
                group,left,ref = rng.choice(choices)
                groups[group].append((left,ref))
                seen.add(ref)
            if all(len(g)==64 for g in groups):
                break
    print('groups',list(map(len,groups)),flush=True)
    assert min(map(len,groups))>=16
    return sum(groups,[])


@torch.inference_mode()
def compare(cases):
    # Fuse once in FP32, retaining the model's FP16 execution dtype.
    if not getattr(net,'scale_fused',False):
        with np.load('/content/mini-scale.npz') as data:
            for i,layer in enumerate(net.model.layers):
                for p in ['gate','up','down']:
                    key = f'blk.{i}.ffn_{p}.weight.lora_'
                    a,b = [torch.tensor(data[key+s],device='cuda',dtype=torch.float32) for s in 'ab']
                    w = getattr(layer.mlp,p+'_proj').weight
                    w.copy_(w.float()+2*(b@a))
        net.scale_fused = True
    net.eval()
    tok.padding_side = 'left'
    eos = [tok.eos_token_id]+[tok.encode(s,add_special_tokens=False)[0] for s in ('。','\n')]
    for length in (32,128,512):
        for width in (1,3):
            out = []
            for i in range(0,len(cases),12):
                batch = cases[i:i+12]
                x = tok([p[-length:] for p,_ in batch],padding=True,return_tensors='pt').to('cuda')
                result = net.generate(input_ids=x.input_ids,attention_mask=x.attention_mask,
                    use_cache=True,do_sample=False,num_beams=width,num_return_sequences=width,
                    max_new_tokens=24,eos_token_id=eos,pad_token_id=tok.pad_token_id)
                strings = tok.batch_decode(result[:,x.input_ids.shape[1]:],skip_special_tokens=True)
                strings = [re.split('[。\n]',s,1)[0] for s in strings]
                out.extend([strings[j:j+width] for j in range(0,len(strings),width)])
            print(length,width,len(out),flush=True)
            json.dump(out,open(f'/content/infer-{length}-{width}.json','w'),ensure_ascii=False)


cases = long_cases()
json.dump(cases,open('/content/infer-cases.json','w'),ensure_ascii=False)
compare(cases)
