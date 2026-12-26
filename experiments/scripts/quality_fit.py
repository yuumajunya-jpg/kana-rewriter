"""Continue the scale adapter with a controlled rank comparison on Colab."""
import numpy as np
from torch.nn.functional import linear, cross_entropy


def quality_rows():
    r = random.Random(432)
    facts = json.load(open('/content/quality-train.json'))
    r.shuffle(facts)
    def cut(a,b):
        commas = [i+1 for i,c in enumerate(b[:-8]) if c=='、']
        k = r.choice(commas) if commas and r.random()<.6 else r.randint(2,len(b)-7)
        return a+b[:k], b[k:]
    def encode(pair):
        a,b = pair
        return [0]+tok.encode(a,add_special_tokens=False)[-64:],tok.encode(b,add_special_tokens=False)[:18]
    def examples():
        for i in range(15360):
            p = i%20
            if p<2:
                yield r.choice(facts[100:])
            elif p<9:
                a,b = r.choice(mail['pairs'])
                yield (a,b) if p<4 else cut(a,b)
            elif p==9:
                b = r.choice(mail['synthetic'])
                yield cut('',b)
            else:
                a,b = r.choice(fresh if fresh else train_pairs)
                yield (a,b) if p<14 else cut(a,b)
    rows = list(map(encode,examples()))
    blocks = []
    for i in range(0,len(rows),3072):
        part = sorted(rows[i:i+3072],key=lambda x:len(x[0])+len(x[1]))
        group = [part[j:j+24] for j in range(0,len(part),24)]
        r.shuffle(group)
        blocks.extend(group)
    return blocks, [list(map(encode,d)) for d in [extra_dev,mail['dev'],facts[:60]]]


def tune(rank, steps):
    torch.manual_seed(643)
    net.requires_grad_(False).eval()
    params,hooks = {},[]
    def attach(layer, key):
        a = torch.nn.Parameter(torch.randn(rank,layer.in_features,device='cuda')*.01)
        b = torch.nn.Parameter(torch.zeros(layer.out_features,rank,device='cuda'))
        params[key+'.lora_a'],params[key+'.lora_b'] = a,b
        def update(mod,args,out):
            return out+2*linear(linear(args[0],a.half()),b.half())
        hooks.append(layer.register_forward_hook(update))

    def loss(batch):
        n = max(len(a)+len(b) for a,b in batch)
        x = torch.tensor([a+b+[0]*(n-len(a)-len(b)) for a,b in batch],device='cuda')
        target = torch.tensor([[-100]*len(a)+b+[-100]*(n-len(a)-len(b)) for a,b in batch],device='cuda')
        h = net.model(input_ids=x[:,:-1],use_cache=False).last_hidden_state
        valid = target[:,1:]!=-100
        logits = net.lm_head(h[valid]).float()
        w = 1+3*(target[:,:-1][valid]==-100).float()
        return (cross_entropy(logits,target[:,1:][valid],reduction='none')*w).mean()

    try:
        for i,block in enumerate(net.model.layers):
            for p in ('gate','up','down'):
                attach(getattr(block.mlp,p+'_proj'),f'blk.{i}.ffn_{p}.weight')
        with np.load('/content/mini-scale.npz') as old, torch.no_grad():
            for k,t in params.items():
                (t[:8] if k.endswith('_a') else t[:,:8]).copy_(torch.from_numpy(old[k]))
        opt = torch.optim.AdamW(params.values(),lr=5e-5)
        best = float('inf')
        for step in range(steps+1):
            if step:
                if step==321:
                    opt.param_groups[0]['lr'] *= .5
                opt.zero_grad(set_to_none=True)
                for i in (0,12):
                    (loss(blocks[step-1][i:i+12])*.5).backward()
                torch.nn.utils.clip_grad_norm_(list(params.values()),1,error_if_nonfinite=True)
                opt.step()
            if step%64==0:
                with torch.no_grad():
                    scores = [np.mean([loss(g[i:i+12]).item() for i in range(0,len(g),12)]) for g in devsets]
                score = scores[0]+scores[1]+.15*scores[2]
                print(rank,step,*scores,score,flush=True)
                if score<best:
                    best = score
                    np.savez(f'/content/quality-{rank}.npz',**{k:t.detach().half().cpu().numpy() for k,t in params.items()})
        return best
    finally:
        for hook in hooks:
            hook.remove()


blocks,devsets = quality_rows()
pilot = {rank:tune(rank,128) for rank in (8,32)}
winner = min(pilot,key=pilot.get)
print('selected',winner,flush=True)
tune(winner,640)
