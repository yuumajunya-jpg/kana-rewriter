"""Development-only selection after qtrain.py in the same kernel."""
import torch.nn.functional as F


@torch.inference_mode()
def devscore():
    refs = list(points(dev))
    total = exact = first = 0
    for start in range(0,len(refs),99):
        batch=refs[start:start+99]
        toks=[tok.encode(a) for _,a,b in batch]
        width=max(map(len,toks))
        x=torch.tensor([[0]*(width-len(t))+t for t in toks],device='cuda')
        mask=torch.tensor([[0]*(width-len(t))+[1]*len(t) for t in toks],device='cuda')
        result=net.generate(input_ids=x,attention_mask=mask,do_sample=False,max_new_tokens=16,
                            pad_token_id=tok.eos_token_id,return_dict_in_generate=True,output_scores=True)
        ids=result.sequences[:,width:].tolist()
        conf=torch.stack([s.float().softmax(-1).amax(-1) for s in result.scores],1).tolist()
        for seq,probs,(_,a,b) in zip(ids,conf,batch):
            parts=[]
            prev=''
            for i,(t,prob) in enumerate(zip(seq,probs)):
                if prob<.15 or t==tok.eos_token_id:break
                text=tok.decode(seq[:i+1])
                if '\ufffd' in text:continue
                if not text.startswith(prev) or len(text)>16 or not text.isprintable():break
                piece=text[len(prev):]
                punct=re.search('[。、！？!?]',piece)
                if punct:
                    parts.append(piece[:punct.end()])
                    break
                if piece.strip():
                    parts.append(piece)
                    prev=text
            if 0<len(parts)<=4 and len(parts[-1])>1 and parts[-1][-1] in '。、！？!?':
                parts=parts[:-1]+[parts[-1][:-1],parts[-1][-1]]
            best=max(len(s) for i in (0,1,2,3,4,len(parts)) if b.startswith(s:=''.join(parts[:i])))
            total+=best
            first+=best>0
            exact+=best==len(b)
    print('dev',total,first,exact,flush=True)
    return total


def select():
    hooks=[]
    weights={}
    def hook(key):
        def apply(module,args,out):
            return out+2*F.linear(F.linear(args[0],weights[key+'.lora_a']),weights[key+'.lora_b'])
        return apply
    for key,layer in net.named_modules():
        m=re.fullmatch(r'model\.layers\.(\d+)\.mlp\.(gate|up|down)_proj',key)
        if m:
            hooks.append(layer.register_forward_hook(hook(f'blk.{m[1]}.ffn_{m[2]}.weight')))
    assert len(hooks)==72
    best=-1
    try:
        for steps in [[128],[256],[384],[512],[256,384,512],[128,256,384,512]]:
            files=[dict(np.load(f'/content/q{i}.npz')) for i in steps]
            mean={k:np.mean([d[k] for d in files],axis=0,dtype=np.float32).astype(np.float16) for k in files[0]}
            weights.update({k:torch.from_numpy(v).cuda() for k,v in mean.items()})
            print(steps,flush=True)
            score=devscore()
            if score>best:
                best=score
                np.savez('/content/qbest.npz',**mean)
                print('best',score,hashlib.sha256(Path('/content/qbest.npz').read_bytes()).hexdigest(),flush=True)
    finally:
        for handle in hooks:handle.remove()

select()

