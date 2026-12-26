"""Short, reproducible CPU LoRA runs on the pinned 440M base."""
import argparse
import json
import random
from pathlib import Path
from types import SimpleNamespace

import torch
from safetensors.torch import save_file
from tokenizers import Tokenizer
from transformers import LlamaConfig, LlamaForCausalLM

from scripts.train_business_small import examples
from scripts.train_context_lora import repetition, reuse

TARGETS = ['q_proj','k_proj','v_proj','o_proj','gate_proj','up_proj','down_proj']


def stop_example(tok, rng):
    # Penalize a possible next copy only when the continuation calls for a change.
    unit = rng.choice('至急 くれぐれも 必ず すぐに しっかり よく どうか 重ねて 誠に ぜひ 大変 何卒 あと少し ちょっと えっと そう いえ 承知しました。 了解しました。 点検 連絡 送信 報告 仮登録 再送 入力例 サンプル'.split())
    if not unit.endswith('。') and rng.random() < .35:
        unit += '、'
    prefix = unit * rng.choice([2,2,3])
    rest = rng.choice(['と繰り返した。','と記載されています。','と念を押しました。','という表示が出ます。'])
    if not prefix.endswith(('、','。')) and rng.random() < .5:
        rest = '、' + rng.choice(['お待ちください。','今すぐ対応します。','申し訳ありません。'])
    def encode(s):
        return tok.backend.encode(s, add_special_tokens=False).ids
    ids = encode(prefix)
    # Retokenization can change the last token. Only penalize an exact token prefix.
    repeated = encode(prefix+unit)
    expected = encode(prefix+rest)
    n = len(ids)
    if (expected[:n] != ids or repeated[:n] != ids or min(len(expected),len(repeated)) <= n
            or expected[n] == repeated[n]):
        return None
    return [1]+expected, n, repeated[n]


def curriculum(tok, count, mode):
    rng = random.Random(492)
    for i, (seq, start) in enumerate(examples(tok, count)):
        if mode in ('middle', 'repeat'):
            if i % 8 < 5:
                start = rng.randint(2, max(2, (len(seq)-1)*2//3))
            if i % 8 == 6 or (mode == 'repeat' and i % 8 == 7):
                prefix, rest = (reuse if i % 8 == 6 else repetition)(rng)
                enc = tok.backend.encode(prefix+rest, add_special_tokens=False)
                seq = [1]+enc.ids
                start = next(j for j, (_, end) in enumerate(enc.offsets) if end > len(prefix))
        yield seq, start


def train(base, out, steps, mode):
    torch.set_num_threads(4)
    torch.manual_seed(2801)
    info = json.loads((base/'info.json').read_text())
    cfg = LlamaConfig.from_json_file(str(base/'config.json'))
    if info['sha'] != '0bfbf24efdcc5e4c57327e9c52e8cd832637adc2':
        raise ValueError('Unexpected revision')
    from safetensors.torch import load_file
    model = LlamaForCausalLM(cfg)
    model.load_state_dict(load_file(base/'model.safetensors'))
    model.requires_grad_(False)
    params = {}

    def attach(name, layer):
        key = 'base_model.model.' + name + '.lora_'
        a = torch.nn.Parameter(torch.randn(16,layer.in_features)*.01)
        b = torch.nn.Parameter(torch.zeros(layer.out_features,16))
        params[key+'A.weight'] = a
        params[key+'B.weight'] = b
        layer.register_forward_hook(lambda _, inputs, y: y + 2*((inputs[0]@a.T)@b.T))

    for name, layer in model.named_modules():
        if name.split('.')[-1] in TARGETS:
            attach(name, layer)
    assert len(params) == 224
    tok = SimpleNamespace(backend=Tokenizer.from_file(str(base/'tokenizer.json')))
    stream = curriculum(tok, steps*8, 'repeat' if mode == 'stop' else mode)
    rng = random.Random(390)
    optimizer = torch.optim.AdamW(params.values(), lr=.0001)
    for step in range(steps):
        batch = [next(stream) for _ in range(8)]
        negatives = []
        if mode == 'stop':
            for _ in range(32):
                row = stop_example(tok, rng)
                if row:
                    batch.append(row[:2])
                    negatives.append(row[2])
                if len(negatives) == 2:
                    break
        ids = torch.nn.utils.rnn.pad_sequence([torch.tensor(seq) for seq,_ in batch], batch_first=True)
        hidden = model.model(ids[:,:-1], use_cache=False).last_hidden_state
        positions = [(i,j) for i,(seq,start) in enumerate(batch)
                     for j in range(start, min(start+4,len(seq)-1))]
        i,j = torch.tensor(positions).T
        logits = model.lm_head(hidden[i,j])
        targets = ids[i,j+1]
        loss = torch.nn.functional.cross_entropy(logits, targets, reduction='none')
        if mode != 'normal':
            first = j < torch.tensor([s for _,s in batch])[i]+2
            loss = loss * (1 + first.float()*(logits.argmax(-1)!=targets))
        if negatives:
            first_neg = (i>=8) & (j == torch.tensor([s for _,s in batch])[i])
            prob = logits[first_neg].softmax(-1)[torch.arange(len(negatives)), negatives]
            loss = loss.mean() - .4*torch.log1p(-prob.clamp(max=.99999)).mean()
        else:
            loss = loss.mean()
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(list(params.values()),1.)
        optimizer.step()
        if step%8 == 0 or step+1 == steps:
            print(step+1, loss.item(), flush=True)
    out.mkdir(parents=True,exist_ok=True)
    save_file(params,str(out/'adapter_model.safetensors'))
    adapter = dict(base_model_name_or_path=info['id'],r=16,lora_alpha=32,use_dora=False,
                   use_rslora=False,fan_in_fan_out=False,target_modules=TARGETS,
                   peft_type='LORA',task_type='CAUSAL_LM',bias='none')
    meta = dict(model=info['id'],revision=info['sha'],variant='440-'+mode,steps=steps)
    for name,data in [('adapter_config',adapter),('metadata',meta)]:
        (out/(name+'.json')).write_text(json.dumps(data,indent=2))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', type=Path, default=Path('build/llm440'))
    p.add_argument('--output', type=Path, default=Path('build/adapter440'))
    p.add_argument('--steps', type=int, default=64)
    p.add_argument('--mode', choices=['hard','normal','middle','repeat','stop'], default='hard')
    args = p.parse_args()
    train(args.base,args.output,args.steps,args.mode)
