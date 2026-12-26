"""Colab continuation of scale_setup.py. Train on three cut points per sentence."""
import numpy as np
import torch
import time
import math


def encode_rows(tok, texts, rng, dense):
    # Make token boundaries at cursor positions without showing the model any future tokens.
    result = []
    for s in texts:
        n = len(s)
        if dense:
            cuts = [rng.randint(4,n//2), rng.randint(n//2+1,n-5), rng.randint(n-4,n-2)]
        else:
            cuts = [n-rng.randint(2,min(32,n-5))]
        ids = tok.encode(s[:cuts[0]])
        labels = []
        for i,j in zip(cuts, cuts[1:]+[n]):
            segment = tok.encode(s[i:j], add_special_tokens=False)
            if j==n:
                segment.append(tok.eos_token_id)
            labels.extend(range(len(ids)-1, len(ids)-1+min(len(segment),4 if dense else 8)))
            ids += segment
        result.append((ids,labels))
    return result


def run_scale():
    rng=random.Random(330)
    torch.manual_seed(872)
    tok,net=load_candidate(NAME)
    net.requires_grad_(False)
    adapters={}
    def attach(layer,key):
        a=torch.nn.Parameter(torch.randn(8,layer.in_features,device='cuda')*.01)
        b=torch.nn.Parameter(torch.zeros(layer.out_features,8,device='cuda'))
        adapters[key+'.lora_a']=a
        adapters[key+'.lora_b']=b
        def update(module,args,output):
            x=args[0]
            return output+2*torch.nn.functional.linear(torch.nn.functional.linear(x,a.half()),b.half())
        layer.register_forward_hook(update)
    names=dict(w1='gate',w2='down',w3='up',gate_proj='gate',down_proj='down',up_proj='up')
    for key,layer in net.named_modules():
        match=re.fullmatch(r'model\.layers\.(\d+)\.(?:feed_forward|mlp)\.(\w+)',key)
        if match and match[2] in names:
            attach(layer,f'blk.{match[1]}.ffn_{names[match[2]]}.weight')
    assert len(adapters)==96
    optimizer=torch.optim.AdamW(adapters.values(),lr=5e-5)
    def save(tag):
        np.savez('/content/mail-scale'+str(tag)+'.npz', **{k:v.detach().half().cpu().numpy() for k,v in adapters.items()})
        print('saved',tag,flush=True)
        screen(tok,net)

    def train(texts,dense,bs,lr):
        for group in optimizer.param_groups:
            group['lr']=lr
        rows=encode_rows(tok,texts,rng,dense)
        rows.sort(key=lambda row:len(row[0]))
        chunks=[rows[i:i+bs] for i in range(0,len(rows),bs)]
        rng.shuffle(chunks)
        start=time.monotonic()
        for it,chunk in enumerate(chunks):
            w=max(len(x) for x,_ in chunk)
            x=torch.tensor([seq+[0]*(w-len(seq)) for seq,_ in chunk],device='cuda')
            ij=torch.tensor([(i,j) for i,(_,labels) in enumerate(chunk) for j in labels],device='cuda')
            i,j=ij.unbind(1)
            optimizer.zero_grad(set_to_none=True)
            hidden=net.model(input_ids=x,use_cache=False).last_hidden_state
            scores=net.lm_head(hidden[i,j])
            loss=torch.nn.functional.cross_entropy(scores.float(),x[i,j+1])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(list(adapters.values()),1,error_if_nonfinite=True)
            optimizer.step()
            if it%40==0:
                print(it,len(chunks),round(loss.item(),3),round(time.monotonic()-start,1),flush=True)

    print('selected',len(corpus),flush=True)
    for offset in range(0,len(corpus),25000):
        train(corpus[offset:offset+25000],True,96,5e-5)
        save(min(offset+25000,len(corpus)))
    # Retune on business mail with a single natural caret, as in deployment.
    synthetic=iter(templates(30000))
    used=set()
    for k in range(1,5):
        texts=[]
        while len(texts)<3072:
            s=next(synthetic) if rng.random()<.36 else rng.choice(pool)
            if len(s)>=12 and s not in blocked and hashlib.sha256(s.encode()).hexdigest() not in hashes:
                texts.append(s)
                used.add(s)
        train(texts,False,24,6e-5 if k<=2 else 3e-5)
        print('unique mail',len(used),flush=True)
        save('m'+str(k))


run_scale()
