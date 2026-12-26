"""LoRA training on Qwen3.5's text MLPs. Use only active rows of the large language head."""
import time
import torch.nn.functional as F

def tune(tok,net,mail_only=False,rank=8):
    torch.manual_seed(872)
    rng=random.Random(778 if mail_only else 321)
    net.requires_grad_(False)
    factors={}
    handles=[]
    def attach(layer,key):
        a=torch.nn.Parameter(torch.randn(rank,layer.in_features,device='cuda')*.01)
        b=torch.nn.Parameter(torch.zeros(layer.out_features,rank,device='cuda'))
        factors[key+'.lora_a']=a
        factors[key+'.lora_b']=b
        def update(module,args,out):
            return out+2*F.linear(F.linear(args[0],a.half()),b.half())
        handles.append(layer.register_forward_hook(update))

    for key,layer in net.named_modules():
        m=re.fullmatch(r'model\.layers\.(\d+)\.mlp\.(gate|up|down)_proj',key)
        if m:
            attach(layer,f'blk.{m[1]}.ffn_{m[2]}.weight')
    assert len(factors)==6*net.config.num_hidden_layers
    if mail_only:
        with np.load('/content/qbest.npz') as state, torch.no_grad():
            for k,v in factors.items():
                v.copy_(torch.from_numpy(state[k]))
    optimizer=torch.optim.AdamW(factors.values(),lr=2e-5 if mail_only else 8e-5)
    rows=[]
    def mail_samples():
        for _ in range(6144):
            s=rng.choice(pool)
            while hashlib.sha256(s.encode()).hexdigest() in hashes:
                s=rng.choice(pool)
            yield s
    for s in (mail_samples() if mail_only else samples(16384)):
        d=rng.choice([3,5,9,rng.randint(2,min(len(s)-4,32)),len(s)//2])
        prefix=tok.encode(s[:-d])
        suffix=(tok.encode(s[-d:],add_special_tokens=False)+[tok.eos_token_id])[:9]
        rows.append((prefix+suffix,len(prefix)))
    chunks=[]
    for start in range(0,len(rows),2048):
        group=sorted(rows[start:start+2048],key=lambda r:len(r[0]))
        batches=[group[i:i+32] for i in range(0,len(group),32)]
        rng.shuffle(batches)
        chunks.extend(batches)
    start=time.monotonic()
    try:
        for step,chunk in enumerate(chunks,1):
            w=max(len(r) for r,_ in chunk)
            x=torch.tensor([r+[0]*(w-len(r)) for r,_ in chunk],device='cuda')
            i,j,weights=torch.tensor([(i,j,2 if j==n-1 else 1) for i,(r,n) in enumerate(chunk)
                for j in range(n-1,len(r)-1)],device='cuda').unbind(1)
            optimizer.zero_grad(set_to_none=True)
            hidden=net.model(input_ids=x,use_cache=False).last_hidden_state
            scores=net.lm_head(hidden[i,j])
            loss=(F.cross_entropy(scores.float(),x[i,j+1],reduction='none')*weights).sum()/weights.sum()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(list(factors.values()),1,error_if_nonfinite=True)
            optimizer.step()
            if step%32==0 or step==1:
                print(step,round(loss.item(),4),round(time.monotonic()-start,1),flush=True)
            if mail_only and step in [64,128,192]:
                np.savez(f'/content/qmail{step}.npz',**{k:v.detach().half().cpu().numpy() for k,v in factors.items()})
                devscore()
            elif not mail_only and step in [128,256,384,512]:
                np.savez(f'/content/q{step}.npz',**{k:v.detach().half().cpu().numpy() for k,v in factors.items()})
                if step==256:
                    optimizer.param_groups[0]['lr']=4e-5
                screen(tok,net)
    finally:
        for h in handles:
            h.remove()

tune(tok,net)
