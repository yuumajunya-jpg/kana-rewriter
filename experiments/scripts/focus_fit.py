"""Colab MiniCPM5 training with the frozen base loaded by mini_load.py."""
import json
import numpy as np
import torch
from torch.nn.functional import linear, cross_entropy


def fit(net, tok, job, tag):
    mini = net.config.model_type == 'llama'
    name = 'mini' if mini else 'lfm3'
    torch.manual_seed(314)
    net.requires_grad_(False).eval()
    data = job
    params = {}
    hooks = []

    def attach(layer, name):
        a = torch.nn.Parameter(torch.randn(8, layer.in_features, device='cuda')*.01)
        b = torch.nn.Parameter(torch.zeros(layer.out_features, 8, device='cuda'))
        params[name+'.lora_a'], params[name+'.lora_b'] = a, b

        def delta(module, args, out):
            return out + 2*linear(linear(args[0], a.to(out.dtype)), b.to(out.dtype))
        hooks.append(layer.register_forward_hook(delta))

    def encode(pair):
        p, s = [tok.encode(x, add_special_tokens=False) for x in pair]
        return ([tok.bos_token_id]+p[-127:] if mini else p[-64:]), s[:32]

    def loss(batch):
        size = max(len(p)+len(s) for p,s in batch)
        x = torch.tensor([p+s+[0]*(size-len(p)-len(s)) for p,s in batch], device='cuda')
        y = torch.tensor([[-100]*len(p)+s+[-100]*(size-len(p)-len(s)) for p,s in batch], device='cuda')
        h = net.model(input_ids=x[:,:-1], use_cache=False).last_hidden_state
        mask = y[:,1:] != -100
        logits = net.lm_head(h[mask]).float()
        weights = 1+(y[:,:-1][mask]==-100).float()*2
        return (cross_entropy(logits, y[:,1:][mask], reduction='none')*weights).mean()

    train = list(map(encode, data['train']))
    dev = list(map(encode, data['dev']))
    for i, block in enumerate(net.model.layers):
        for key, proj in [('w1','gate'),('w2','down'),('w3','up')]:
            layer = getattr(block.mlp, proj+'_proj') if mini else getattr(block.feed_forward,key)
            attach(layer, f'blk.{i}.ffn_{proj}.weight')
    try:
        opt = torch.optim.AdamW(params.values(), lr=.00015)
        best = float('inf')
        import random
        rng=random.Random(931)
        batches=[]
        large = len(train) >= 10000
        epochs = 2 if large else 3
        for epoch in range(epochs):
            rng.shuffle(train)
            if large:
                train.sort(key=lambda pair:len(pair[0])+len(pair[1]))
            chunk=[train[i:i+16] for i in range(0,len(train),16)]
            if large:
                rng.shuffle(chunk)
            batches.extend(chunk)
        interval=len(batches)//epochs
        best_step = 0
        for step in range(len(batches)+1):
            if step:
                if step == (251 if large else interval+1):
                    opt.param_groups[0]['lr'] = .00006
                opt.zero_grad(set_to_none=True)
                v = loss(batches[step-1])
                v.backward()
                torch.nn.utils.clip_grad_norm_(list(params.values()), 1, error_if_nonfinite=True)
                opt.step()
            if (step%125==0 if large else step%interval in (0, interval//2)):
                with torch.no_grad():
                    score = np.mean([loss(dev[i:i+12]).item() for i in range(0,len(dev),12)])
                print(step,score,flush=True)
                if score < best:
                    best = score
                    best_step = step
                    np.savez(f'/content/mini-{tag}.npz', **{k:v.detach().half().cpu().numpy() for k,v in params.items()})
                if large and step >= interval and step-best_step >= 250:
                    break
    finally:
        for hook in hooks:
            hook.remove()


fit(net, tok, job, tag)
