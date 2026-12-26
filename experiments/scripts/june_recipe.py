"""Colab recipe assembled with build_june.py."""
from huggingface_hub import hf_hub_download
NAME = 'LiquidAI/LFM2.5-1.2B-JP-202606'
CANDIDATES[NAME] = '52b8b4475311a63bf839c6494f78f8ad59d13515'
test, dev, training = split_mail(hf_hub_download('pfnet/japanese-mail-bench','data/test.jsonl',
                                repo_type='dataset',revision=REV,token=False))
MESSAGES = [g[0] for g in dev if g]
blocked = set(sum(test+dev, []))
pool = sum(training, [])
if broad:
    TEMPLATES = TEMPLATES.strip() + "\n" + EXTRA.strip()


def samples(count):
    rng = random.Random(803 if focus else 604)
    synthetic = iter(templates(count*2))
    seen = 0
    while seen < count:
        s = next(synthetic) if rng.random() < (.54 if broad else .14 if focus else .28) else rng.choice(pool)
        if s not in blocked and hashlib.sha256(s.encode()).hexdigest() not in hashes:
            yield s
            seen += 1

import re
import numpy as np
import torch


def train_mail(name, steps, batch_size=16):
    import random
    rng = random.Random(550 if focus else 321)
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
        m = re.fullmatch(r'model\.layers\.(\d+)\.(?:feed_forward|mlp)\.(\w+)', key)
        if m and m[2] in names:
            attach(layer, f'blk.{m[1]}.ffn_{names[m[2]]}.weight')
    assert len(adapters) == 6*net.config.num_hidden_layers, list(net.state_dict())[:14]
    optimizer = torch.optim.AdamW(adapters.values(), lr=.00008)
    examples = iter(samples(steps*batch_size))
    print('base', flush=True)
    screen(tok, net)
    for step in range(1, steps+1):
        rows, targets = [], []
        for _ in range(batch_size):
            sentence = next(examples)
            limit = min(36, len(sentence)-5) if focus else min(30, len(sentence)//2)
            d = rng.randint(2, limit)
            prefix = tok.encode(sentence[:-d])
            suffix = tok.encode(sentence[-d:], add_special_tokens=False)
            suffix = (suffix + [tok.eos_token_id])[:5 if focus else 8]
            rows.append(prefix + suffix)
            targets.append([-100]*len(prefix) + suffix)
        width = max(map(len, rows))
        x = torch.tensor([r+[0]*(width-len(r)) for r in rows], device='cuda')
        labels = torch.tensor([r+[-100]*(width-len(r)) for r in targets], device='cuda')
        optimizer.zero_grad(set_to_none=True)
        if focus:
            logits = net(input_ids=x, use_cache=False).logits[:, :-1]
            target = labels[:, 1:]
            per = torch.nn.functional.cross_entropy(logits.float().transpose(1,2), target, reduction='none')
            active = target.ne(-100)
            weights = active * (1.0 + 2.0 * (active.cumsum(1)==1))
            loss = (per * weights).sum() / weights.sum()
        else:
            loss = net(input_ids=x, labels=labels, use_cache=False).loss
        loss.backward()
        torch.nn.utils.clip_grad_norm_(list(adapters.values()), 1, error_if_nonfinite=True)
        optimizer.step()
        if step % 8 == 0:
            print(step, round(loss.item(), 4), flush=True)
        if step in (64, 128, 224, 320, steps):
            tag = 'broad-' if broad else 'focus-' if focus else 'june-'
            np.savez(f'/content/mail-{tag}{step}.npz', **{k:v.detach().half().cpu().numpy() for k,v in adapters.items()})
            screen(tok, net)


train_mail(NAME, 320 if focus else 400)

