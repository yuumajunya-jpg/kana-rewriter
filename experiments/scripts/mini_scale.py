"""MiniCPM5 adjacent-sentence LoRA. Run after mini_corpus.py."""
import numpy as np
import time
from torch.nn.functional import linear, cross_entropy


def scale(attention=False):
    rng = random.Random(173)
    torch.manual_seed(173)
    net.requires_grad_(False).eval()
    params, hooks = {}, []
    def attach(layer, name):
        a = torch.nn.Parameter(torch.randn(8, layer.in_features, device='cuda')*.01)
        b = torch.nn.Parameter(torch.zeros(layer.out_features,8,device='cuda'))
        params[name+'.lora_a'], params[name+'.lora_b'] = a,b
        def delta(module,args,out):
            return out + 2*linear(linear(args[0],a.half()),b.half())
        hooks.append(layer.register_forward_hook(delta))

    def encode(a,b,dense):
        ids = [0]+tok.encode(a,add_special_tokens=False)[-64:]
        cuts = [0]
        if dense:
            preferred = [i for i in range(2,len(b)-3) if b[i-1] in '、にはをてもがで']
            rng.shuffle(preferred)
            for i in sorted(preferred,key=lambda j:b[j-1]!='、') + rng.sample(range(2,len(b)-2),len(b)-4):
                if all(abs(i-j)>=2 for j in cuts):
                    cuts.append(i)
                if len(cuts)==4:
                    break
        positions, weights = [], []
        cuts.sort()
        for i,j in zip(cuts,cuts[1:]+[len(b)]):
            seg = tok.encode(b[i:j],add_special_tokens=False)
            if not dense:
                seg = seg[:20]
            for k in range(min(len(seg),10 if dense else 20)):
                positions.append(len(ids)-1+k)
                weights.append(1 if k else (4 if dense and i==0 else 3))
            ids += seg
        return ids,positions,weights,len(cuts)

    train = [encode(a,b,True) for a,b in train_pairs]
    focus = [encode(*rng.choice(mail['pairs']),True) for _ in range(7168)]
    for b in rng.sample(mail['synthetic'],1024):
        focus.append(encode(b[:5],b[5:],True))
    rng.shuffle(focus)
    print('rows/cuts',len(train+focus),sum(x[3] for x in train+focus),flush=True)
    devs = [[encode(p,s,False) for p,s in group] for group in (extra_dev,mail['dev'])]

    def loss(batch):
        width = max(len(x[0]) for x in batch)
        x = torch.tensor([ids+[0]*(width-len(ids)) for ids,*_ in batch],device='cuda')
        ii = torch.tensor([i for i,row in enumerate(batch) for _ in row[1]],device='cuda')
        jj = torch.tensor([j for row in batch for j in row[1]],device='cuda')
        weights = torch.tensor([w for row in batch for w in row[2]],device='cuda')
        h = net.model(input_ids=x[:,:-1],use_cache=False).last_hidden_state
        pred = net.lm_head(h[ii,jj]).float()
        return (weights*cross_entropy(pred,x[ii,jj+1],reduction='none')).mean()

    batches = []
    for group in (train[:18432]+focus[:2048],train[18432:]+focus[2048:]):
        group.sort(key=lambda row:len(row[0]))
        blocks = [group[i:i+32] for i in range(0,len(group),32)]
        rng.shuffle(blocks)
        batches.extend(blocks)
    for i, block in enumerate(net.model.layers):
        for proj in ['gate','down','up']:
            attach(getattr(block.mlp,proj+'_proj'), f'blk.{i}.ffn_{proj}.weight')
    if attention:
        # Initialize after all MLP matrices to preserve the baseline RNG sequence.
        for i, block in enumerate(net.model.layers):
            for proj in 'qkvo':
                key = 'output' if proj == 'o' else proj
                attach(getattr(block.self_attn,proj+'_proj'), f'blk.{i}.attn_{key}.weight')
    try:
        opt = torch.optim.AdamW(params.values(),lr=.00012)
        best = float('inf')
        start = time.time()
        for step in range(len(batches)+1):
            if step:
                if step in (641,897):
                    opt.param_groups[0]['lr'] *= .5
                opt.zero_grad(set_to_none=True)
                batch = batches[step-1]
                size = 8 if len(batch[-1][0])>84 else 16
                for i in range(0,32,size):
                    (loss(batch[i:i+size])*(size/32)).backward()
                torch.nn.utils.clip_grad_norm_(list(params.values()),1,error_if_nonfinite=True)
                opt.step()
            if step%64==0:
                with torch.no_grad():
                    scores = [np.mean([loss(d[i:i+12]).item() for i in range(0,len(d),12)]) for d in devs]
                print(step, *scores, int(time.time()-start),flush=True)
                if sum(scores)<best:
                    best = sum(scores)
                    path = '/content/mini-attn.npz' if attention else '/content/mini-scale.npz'
                    np.savez(path,**{k:v.detach().half().cpu().numpy() for k,v in params.items()})
                    print('saved',step,flush=True)
    finally:
        for hook in hooks:
            hook.remove()


scale(attention=globals().get('MINI_ATTENTION', False))
