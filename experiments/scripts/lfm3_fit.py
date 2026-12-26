"""Colab T4, execute after lfm3_load.py or mini_load.py."""
import json
import numpy as np
import torch
from torch.nn.functional import linear, cross_entropy


def fit(net, tok):
    mini = net.config.model_type == 'llama'
    name = 'mini' if mini else 'lfm3'
    torch.manual_seed(314)
    net.requires_grad_(False).eval()
    data = json.load(open('/content/lfm3-fit.json'))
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
        return ([tok.bos_token_id]+p[-63:] if mini else p[-64:]), s[:20]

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
        for step in range(257):
            if step:
                if step == 161:
                    opt.param_groups[0]['lr'] = .00006
                opt.zero_grad(set_to_none=True)
                v = loss(train[(step-1)*24:step*24])
                v.backward()
                torch.nn.utils.clip_grad_norm_(list(params.values()), 1, error_if_nonfinite=True)
                opt.step()
            if step%32 == 0:
                with torch.no_grad():
                    score = np.mean([loss(dev[i:i+12]).item() for i in range(0,len(dev),12)])
                print(step,score,flush=True)
                if score < best:
                    best = score
                    np.savez(f'/content/{name}-best.npz', **{k:v.detach().half().cpu().numpy() for k,v in params.items()})
    finally:
        for hook in hooks:
            hook.remove()


fit(net,tok)
