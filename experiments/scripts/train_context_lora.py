"""Matched-budget continuation of kana-extended. Run from repository root."""
import argparse
import bz2
import hashlib
import json
from pathlib import Path
import random
import shutil

BASE = Path('models/real-ja')
SOURCE = Path('models/adapters/kana-extended')
ROOT = Path('build/context-lora')
SEED = 391


def split():
    raw = (BASE/'ja.bz2').read_bytes()
    if hashlib.sha256(raw).hexdigest() != json.loads((SOURCE/'metadata.json').read_text())['corpus_sha256']:
        raise ValueError('Unexpected corpus')
    sentences = sorted({line.split('\t')[-1] for line in bz2.decompress(raw).decode().splitlines()
                        if 55 < len(line.split('\t')[-1]) <= 256 and line.endswith(('。', '！', '？'))})
    rng = random.Random(SEED)
    rng.shuffle(sentences)
    test = sentences[:160]
    prefixes = {s[:24] for s in test}
    return [s for s in sentences if s[:24] not in prefixes], test


def reuse(rng):
    nouns = ('請求書 納品書 契約書 報告書 説明書 発注書 仕様書 設計図 申込書 領収書 計画書 検査表 '
             '印刷機 洗濯機 加湿器 乾燥機 充電器 扇風機 測定器 温度計 体重計 電子辞書 携帯電話 時計 '
             '管理画面 編集画面 表示設定 共有設定 操作履歴 登録情報 保存先 予測機能 監視機能 認証機能').split()
    noun = rng.choice(nouns)
    intro = rng.choice(['先日ご相談いただいた', '先ほど話題になった', '先週の会議で取り上げた'])
    middle = rng.choice(['について、いくつか気になる点があります。後ほど詳しくお伝えしますが、まずは',
                         'の件でご連絡しました。先ほど担当者にも確認しましたので、改めて',
                         'に関して質問があります。少し前にもお聞きしたかもしれませんが、その後の'])
    return intro+noun+middle+noun[:1], noun[1:]+'の'


def repetition(rng):
    a, b = rng.choice([('ゆっくり','進んでいく。'), ('何度も','読み返した。'), ('少しずつ','慣れていった。'),
                       ('ずっと','待っていた。'), ('とても','うれしかった。'), ('一歩ずつ','前に進む。'),
                       ('もっと','知りたい。'), ('まだまだ','時間がかかる。')])
    p = rng.choice(['昨日は','私は','あの時は','その後も','それでも','今は'])
    return (p+a+a, b) if rng.random()<.5 else (p+a+a[:1], a[1:]+b)


def samples(mode, train, count):
    rng = random.Random(SEED)
    for i in range(count):
        s = rng.choice(train)
        pos = len(s)-rng.randint(3, 12)
        cap = rng.choices([16,32,64,128,256], [10,20,40,25,5])[0]
        first = max(0, pos-cap)
        variant = random.Random(SEED+i)
        if mode >= 'C' and i%4 == 0:
            yield reuse(variant)
        elif mode >= 'D' and i%8 in (1,2,3):
            if i%8 == 1:
                group = (s,first,pos)
            s,first,pos = group
            j = pos-2*(3-i%8)
            yield s[first:j], s[j:j+12]
        elif mode >= 'E' and i%8 == 7:
            yield repetition(variant)
        else:
            yield s[first:pos], s[pos:]


def mixed(train, short, count):
    rng = random.Random(SEED)
    for _ in range((count+19)//20):
        batch = rng.sample(short, 8)
        for _ in range(4):
            s = rng.choice(train)
            pos = len(s)-rng.randint(3,12)
            batch.append((s[max(0,pos-rng.choice([32,64,128])):pos],s[pos:]))
        for _ in range(2):
            batch.append(reuse(rng))
        intro, _ = reuse(rng)
        batch.append((intro[:-1]+'詳','細をお知らせします。'))
        s = rng.choice(train)
        pos = len(s)-rng.randint(3,8)
        for j in (pos-4,pos-2,pos):
            batch.append((s[max(0,pos-64):j],s[j:]))
        batch.extend(repetition(rng) for _ in range(2))
        rng.shuffle(batch)
        yield from batch


def encode(tok, suffix, row):
    a, b = row
    x = [1]+tok.encode(a, add_special_tokens=False).ids
    y = suffix.encode(b, add_special_tokens=False).ids
    if not y or tok.decode(x[1:]+y, skip_special_tokens=False) != a+b:
        return None
    if b.endswith(('。','？','！')):
        y.append(2)
    return x, y


def main(args):
    import torch
    from torch import nn
    from safetensors.torch import load_file, save_file
    from transformers import LlamaConfig, LlamaForCausalLM
    from tokenizers import Tokenizer
    torch.set_num_threads(3)
    torch.manual_seed(SEED)
    train, test = split()
    tok = Tokenizer.from_file(str(BASE/'tokenizer.json'))
    suffix = Tokenizer.from_str(tok.to_str())
    suffix.normalizer = None
    cfg = LlamaConfig.from_json_file(str(BASE/'config.json'))
    with torch.device('meta'):
        model = LlamaForCausalLM(cfg)
    model.load_state_dict(load_file(BASE/'model.safetensors'), assign=True)
    model.model.rotary_emb = type(model.model.rotary_emb)(config=cfg)
    model.float().requires_grad_(False).eval()
    source = load_file(SOURCE/'adapter_model.safetensors')
    params = {}

    def hook(name):
        a, b = [nn.Parameter(source['base_model.model.' + name + '.lora_'+k+'.weight'].float().clone())
                for k in 'AB']
        for k, w in zip('AB', (a,b)):
            params['base_model.model.' + name + '.lora_'+k+'.weight'] = w

        def apply(module, inputs, result):
            return result + 2 * ((inputs[0] @ a.T) @ b.T)
        return apply

    for name, mod in model.named_modules():
        if 'base_model.model.'+name+'.lora_A.weight' in source:
            mod.register_forward_hook(hook(name))
    assert params.keys() == source.keys() and len(params) == 168
    print('train pool', len(train), 'test', len(test))
    for mode in args.modes:
        for k, p in params.items():
            p.data.copy_(source[k])
        opt = torch.optim.AdamW(params.values(), lr=args.lr)
        count = args.steps*args.batch*2
        if mode == 'F':
            from scripts.evaluate_llmjp_onnx import corpus_rows
            data = mixed(train, corpus_rows(BASE.parent, partition='replay'), count)
        else:
            data = samples(mode, train, count)
        rows = filter(None, (encode(tok,suffix,row) for row in data))
        lengths = []
        for step in range(args.steps):
            batch = [next(rows) for _ in range(args.batch)]
            seq, index, labels = [], [], []
            for i, (x,y) in enumerate(batch):
                seq.append(torch.tensor(x+y[:-1]))
                lengths.append(len(x))
                index.extend((i,len(x)-1+j) for j in range(len(y)))
                labels.extend(y)
            ids = nn.utils.rnn.pad_sequence(seq, batch_first=True)
            opt.zero_grad(set_to_none=True)
            h = model.model(input_ids=ids, use_cache=False).last_hidden_state
            logits = model.lm_head(h[tuple(torch.tensor(index).T)])
            loss = nn.functional.cross_entropy(logits, torch.tensor(labels))
            loss.backward()
            nn.utils.clip_grad_norm_(params.values(), 1., error_if_nonfinite=True)
            opt.step()
            if step%8 == 0:
                print(mode, step+1, round(loss.item(),3),flush=True)
        out = ROOT/mode
        out.mkdir(parents=True,exist_ok=True)
        save_file(params,out/'adapter_model.safetensors')
        shutil.copyfile(SOURCE/'adapter_config.json',out/'adapter_config.json')
        meta = json.loads((SOURCE/'metadata.json').read_text())
        (out/'metadata.json').write_text(json.dumps(dict(model=meta['model'], revision=meta['revision'],
            variant='context-'+mode, parent=meta['variant'], seed=SEED, steps=args.steps,
            lr=args.lr, batch=args.batch, mean_input_tokens=sum(lengths)/len(lengths))),encoding='utf8')
        print(mode,'saved',flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--modes', default='BCDE')
    parser.add_argument('--lr', type=float, default=6e-5)
    parser.add_argument('--batch', type=int, default=8)
    parser.add_argument('--steps', type=int, default=64)
    args = parser.parse_args()
    if not args.modes or set(args.modes)-set('BCDEF'):
        parser.error('Expected modes B through F')
    main(args)
