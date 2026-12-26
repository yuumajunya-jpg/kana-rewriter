"""Run after screen_mail_models.py and mail_corpus.py in the same Colab kernel."""
import gc
import re
import numpy as np
import torch


def train_mail(name, steps=96, batch_size=16, *, split=False):
    import random
    rng = random.Random(321)
    torch.manual_seed(872)
    tok, net = load_candidate(name)
    net.requires_grad_(False)
    adapters = {}
    rank = 8

    def attach(layer, key):
        a = torch.nn.Parameter(torch.randn(rank, layer.in_features, device='cuda') * .01)
        b = torch.nn.Parameter(torch.zeros(layer.out_features, rank, device='cuda'))
        adapters[key+'.lora_a'] = a
        adapters[key+'.lora_b'] = b

        def update(module, args, output):
            x = args[0]
            delta = torch.nn.functional.linear(torch.nn.functional.linear(x, a.to(x.dtype)), b.to(x.dtype))
            return output + delta * 2
        layer.register_forward_hook(update)

    names = dict(w1='gate', w2='down', w3='up', gate_proj='gate', down_proj='down', up_proj='up')
    for key, layer in net.named_modules():
        m = re.fullmatch(r'model.layers.(\d+)\.(?:feed_forward|mlp)\.(\w+)', key)
        if m and m[2] in names:
            attach(layer, f'blk.{m[1]}.ffn_{names[m[2]]}.weight')
    assert len(adapters) == 6*net.config.num_hidden_layers, list(net.state_dict())[:14]
    optimizer = torch.optim.AdamW(adapters.values(), lr=.00012)
    examples = iter(samples(steps*batch_size))
    print('base', flush=True)
    screen(tok, net)
    for step in range(1, steps+1):
        rows, targets = [], []
        for _ in range(batch_size):
            sentence = next(examples)
            if split:
                d = rng.randint(2, min(len(sentence)-4, 14))
                prefix = tok.encode(sentence[:-d])
                suffix = tok.encode(sentence[-d:], add_special_tokens=False)
                rows.append(prefix + suffix)
                targets.append([-100]*len(prefix) + suffix)
            else:
                rows.append(tok.encode(sentence))
                targets.append(rows[-1])
        width = max(map(len, rows))
        x = torch.tensor([r+[0]*(width-len(r)) for r in rows], device='cuda')
        labels = torch.tensor([r+[-100]*(width-len(r)) for r in targets], device='cuda')
        optimizer.zero_grad(set_to_none=True)
        loss = net(input_ids=x, labels=labels, use_cache=False).loss
        loss.backward()
        torch.nn.utils.clip_grad_norm_(list(adapters.values()), 1, error_if_nonfinite=True)
        optimizer.step()
        if step % 8 == 0:
            print(step, round(loss.item(), 4), flush=True)
        if step in (32, 64, steps):
            tag = 'split-' if split else ''
            np.savez(f'/content/mail-{tag}{step}.npz', **{k:v.detach().half().cpu().numpy() for k,v in adapters.items()})
            screen(tok, net)


train_mail('LiquidAI/LFM2.5-1.2B-JP', split=True)
gc.collect()
torch.cuda.empty_cache()
