"""Paired continuation of mini-scale. Run after long_data.py on Colab."""
import numpy as np
import time
from torch.nn.functional import linear, cross_entropy


def encode(pair, chars=512):
    a,b = pair
    p = tok.encode(a[-chars:],add_special_tokens=False)
    s = tok.encode(b,add_special_tokens=False)[:20]
    return p,s


def tune(tag, batches, validation):
    torch.manual_seed(732)
    net.requires_grad_(False).eval()
    hooks,params = [],{}
    def attach(layer,key):
        a,b = [torch.nn.Parameter(torch.tensor(old[key+s],device='cuda',dtype=torch.float32)) for s in 'ab']
        params[key+'a'],params[key+'b'] = a,b
        def update(mod,args,out):
            return out+2*linear(linear(args[0],a.half()),b.half())
        hooks.append(layer.register_forward_hook(update))

    def loss(batch,short=False):
        rows = [([0]+(a[-64:] if short else a),b) for a,b in batch]
        size = max(len(a)+len(b) for a,b in rows)
        x = torch.tensor([a+b+[0]*(size-len(a)-len(b)) for a,b in rows],device='cuda')
        target = torch.tensor([[-100]*len(a)+b+[-100]*(size-len(a)-len(b)) for a,b in rows],device='cuda')
        h = net.model(input_ids=x[:,:-1],use_cache=False).last_hidden_state
        mask = target[:,1:]!=-100
        logits = net.lm_head(h[mask]).float()
        w = 1+3*(target[:,:-1][mask]==-100).float()
        # Normalize by examples, independent of microbatch size.
        per = cross_entropy(logits,target[:,1:][mask],reduction='none')*w
        denom = (target[:,1:]!=-100).sum(1)+3
        return (per/denom[mask.nonzero()[:,0]]).sum()/len(batch)

    try:
        with np.load('/content/mini-scale.npz') as old:
            for i,block in enumerate(net.model.layers):
                for p in ['gate','down','up']:
                    attach(getattr(block.mlp,p+'_proj'),f'blk.{i}.ffn_{p}.weight.lora_')
        opt = torch.optim.AdamW(params.values(),lr=4e-5)
        best = float('inf')
        start = time.time()
        for step in range(len(batches)+1):
            if step:
                if step==len(batches)//2+1:
                    opt.param_groups[0]['lr'] *= .5
                opt.zero_grad(set_to_none=True)
                batch = batches[step-1]
                size = 8 if tag=='short' else (2 if max(len(a)+len(b) for a,b in batch)<480 else 1)
                for i in range(0,len(batch),size):
                    (loss(batch[i:i+size],tag=='short')*(size/len(batch))).backward()
                torch.nn.utils.clip_grad_norm_(list(params.values()),1,error_if_nonfinite=True)
                opt.step()
            if step%32==0 or step==len(batches):
                with torch.no_grad():
                    scores = [float(np.mean([loss(g[i:i+4]).item() for i in range(0,len(g),4)])) for g in validation]
                print(tag,step,*scores,round(time.time()-start),flush=True)
                if sum(scores)<best:
                    best=sum(scores)
                    np.savez('/content/mini-'+tag+'.npz',**{k:v.detach().half().cpu().numpy() for k,v in params.items()})
                    print('saved',step,flush=True)
    finally:
        for hook in hooks:
            hook.remove()


rows = sorted(map(encode,train),key=lambda x:len(x[0])+len(x[1]))
print('input tokens',np.percentile([len(a) for a,b in rows],[0,50,100]),flush=True)
batches = [rows[i:i+16] for i in range(0,len(rows),16)]
random.Random(742).shuffle(batches)
validation = [[encode(pair,n) for pair in dev] for n in (128,512)]
tune('long',batches,validation)
tune('short',batches,validation)
