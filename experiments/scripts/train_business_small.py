"""Local GPT-2 Small LoRA pilot. Keep original model and tokenizer intact."""
import argparse
import json
import random
import shutil
from pathlib import Path

from kana_rewriter.completion import BundledTokenizer

BASE = Path('models/completion-eval/japanese-gpt2-small')
TOK = Path('models/onnx-small/rinna-tokenizer.json')


def business(rng):
    templates = [
        ('先日は 昨日は 本日は 先週は このたびは', 'ご多忙の中 お忙しい中 お忙しいところ',
         'ご参加 ご協力 ご来社 ご返信 ご回答 ご説明 ご連絡 ご対応', 'いただき いただき、 くださり、',
         'ありがとうございました。 ありがとうございます。 誠にありがとうございました。'),
        ('お手数ですが、 恐れ入りますが、 念のため、 お忙しいところ恐縮ですが、',
         '添付の 下記の 先日お送りした 最新の 更新後の', '資料 内容 議事録 書類 見積書 申請書 請求書',
         'を', 'ご確認ください。 ご確認いただけますでしょうか。 ご確認いただけますと幸いです。'),
        ('本日中に 明日までに 後ほど 午後に 準備が整い次第、 改めて',
         '報告書を 見本を 契約書を 必要書類を 資料を 申込書を 回答を',
         'メールで 郵送で 担当者宛てに 事務局まで', 'お送りします。 お送りいたします。 送付いたします。'),
        ('明日の 来週の 午後の 次回の 今週の 本日の','会議 打ち合わせ 説明会 面談 訪問 研修 作業',
         'について、 の件ですが、 については、','予定どおりです。 確認します。 担当者に確認します。 後ほど連絡します。 詳細を共有します。 日程を調整します。'),
        ('各担当者は お手数ですが、 業務終了後に 本日中に 作業後に 事前に',
         '申請書を 作業報告書を 議事録を 在庫表を 管理表を 修正内容を 進捗状況を',
         '確認 共有 提出 登録 更新 保存','してください。 しておいてください。 するようお願いします。 していただけますか。'),
        ('発注内容に 仕様に 納品日に 請求金額に 登録情報に 日程に',
         '変更がある 不明な点がある 誤りがある 問題がある','場合は、 ときは、 際は、',
         '担当者まで 事務局まで こちらまで 営業部まで 速やかに','ご連絡ください。 お知らせください。 ご一報ください。'),
    ]
    if rng.random()<.2:
        day = rng.choice('来週の月曜日 今週の金曜日 今月末 明日の午後 来週末 翌営業日'.split())
        topic = rng.choice('納期 納品日 開催日 受取日 提出期限 返却日 発送日'.split())
        return f'先方に確認したところ、{topic}は{day}に決まりました。念のため、{topic}は{day}です。'
    return ''.join(rng.choice(group.split()) for group in rng.choice(templates))


def examples(tokenizer, count):
    from scripts.evaluate_llmjp_onnx import corpus_rows
    replay = corpus_rows(Path('models'),partition='replay')
    data = json.loads(Path('models/adapters/kana-business-H/business.json').read_text('utf8'))
    excluded = set(data['texts']) | set(Path('tests/completion_business_extra.txt').read_text('utf8').splitlines())
    excluded.update(a+b for a,b in data['details'])
    rng = random.Random(2801)
    rng.shuffle(replay)
    seen = set()
    while len(seen)<count:
        if len(seen)%8<5:
            s = business(rng)
        else:
            s = ''.join(replay.pop())
        s = s.lower()
        if s in excluded or s in seen:
            continue
        cut = rng.randrange(max(5,len(s)-12),len(s)-1) if len(seen)%2 else rng.randrange(5,len(s)-1)
        enc = tokenizer.backend.encode(s,add_special_tokens=False)
        if tokenizer.backend.decode(enc.ids)!=s or len(enc.ids)>64:
            continue
        # A token straddling the caret is part of the target, as in prefix extension.
        first = next(j for j,(_,end) in enumerate(enc.offsets) if end>cut)
        seen.add(s)
        yield [1]+enc.ids, first


def main(args):
    import torch
    import torch.nn.functional as F
    from safetensors.torch import load_file, save_file
    torch.set_num_threads(3)
    torch.manual_seed(2801)
    out = args.output
    out.mkdir(parents=True,exist_ok=True)
    data = iter(examples(BundledTokenizer(TOK),args.steps*8))
    weights = {k:v.float() for k,v in load_file(BASE/'model.safetensors').items()
               if not k.endswith(('attn.bias','masked_bias')) or k.endswith('c_attn.bias')}
    def w(k):
        return weights['transformer.'+k]
    params = {}
    for k,v in weights.items():
        if k.endswith(('c_attn.weight','c_proj.weight','c_fc.weight')):
            params[k+'.a']=torch.nn.Parameter(torch.randn(v.shape[0],16)*.02)
            params[k+'.b']=torch.nn.Parameter(torch.zeros(16,v.shape[1]))
    assert len(params)==96
    opt = torch.optim.AdamW(params.values(),lr=.00015)
    def linear(x,name):
        k='transformer.'+name+'.weight'
        return x@weights[k]+w(name+'.bias')+2*((x@params[k+'.a'])@params[k+'.b'])
    def norm(x,name):
        return F.layer_norm(x,(768,),w(name+'.weight'),w(name+'.bias'),1e-5)
    for step in range(1,args.steps+1):
        batch=[next(data) for _ in range(8)]
        ids=torch.nn.utils.rnn.pad_sequence([torch.tensor(x) for x,_ in batch],batch_first=True)
        labels=torch.full_like(ids,-100)
        for i,(seq,first) in enumerate(batch):
            labels[i,first:len(seq)]=torch.tensor(seq[first+1:]+[2])
        opt.zero_grad(set_to_none=True)
        x=w('wte.weight')[ids]+w('wpe.weight')[:ids.shape[1]]
        for i in range(12):
            layer=f'h.{i}.'
            qkv=linear(norm(x,layer+'ln_1'),layer+'attn.c_attn')
            q,k,v=[t.reshape(8,-1,12,64).transpose(1,2) for t in qkv.chunk(3,-1)]
            a=F.scaled_dot_product_attention(q,k,v,is_causal=True).transpose(1,2).reshape_as(x)
            x=x+linear(a,layer+'attn.c_proj')
            y=linear(norm(x,layer+'ln_2'),layer+'mlp.c_fc')
            x=x+linear(F.gelu(y,approximate='tanh'),layer+'mlp.c_proj')
        mask=labels!=-100
        logits=norm(x,'ln_f')[mask]@w('wte.weight').T
        loss=F.cross_entropy(logits,labels[mask])
        loss.backward()
        torch.nn.utils.clip_grad_norm_(params.values(),1.,error_if_nonfinite=True)
        opt.step()
        if step==1 or step%16==0:
            print(step,round(loss.item(),3),flush=True)
            save_file(params,out/'lora.safetensors')
    with torch.no_grad():
        for k in weights:
            if k+'.a' in params:
                weights[k].addmm_(params[k+'.a'],params[k+'.b'],alpha=2)
    save_file(weights,out/'model.safetensors')
    shutil.copyfile(BASE/'config.json',out/'config.json')
    shutil.copyfile(TOK,out/TOK.name)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--steps',type=int,default=128)
    p.add_argument('--output',type=Path,default=Path('build/small-business'))
    main(p.parse_args())
