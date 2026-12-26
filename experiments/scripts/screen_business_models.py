"""FP32 batch screening on identical business prompts, without partial-token rewind."""
import argparse
import gc
import json
from pathlib import Path

from kana_rewriter.completion import BundledTokenizer, blocks
from scripts.evaluate_business import business_groups
from scripts.report_context_lora import interval


def run(name,prompts):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    torch.set_num_threads(3)
    folder=Path('models/completion-eval')/name
    model=AutoModelForCausalLM.from_pretrained(folder,local_files_only=True,
                                               use_safetensors=True,dtype=torch.float32).eval()
    if name.startswith('japanese-gpt2-'):
        if (folder/'spiece.model').read_bytes()!=(folder.parent/'japanese-gpt2-small/spiece.model').read_bytes():
            raise ValueError('Unexpected tokenizer')
        tokenizer=BundledTokenizer(Path('models/onnx-small/rinna-tokenizer.json'))
        encode=lambda s:[1]+tokenizer.encode(s,add_special_tokens=False)
    else:
        tokenizer=AutoTokenizer.from_pretrained(folder,local_files_only=True)
        encode=lambda s:tokenizer.encode(s,add_special_tokens=True)
    def decode(ids):
        return tokenizer.decode(ids,skip_special_tokens=True,clean_up_tokenization_spaces=False)
    stop=set(tokenizer.all_special_ids)|{model.config.eos_token_id}
    ids=[encode(a) for a,b in prompts]
    prefix=[decode(seq) for seq in ids]
    candidates=[[] for _ in prompts]
    order=sorted(range(len(ids)),key=lambda i:len(ids[i]))
    with torch.inference_mode():
        for offset in range(0,len(order),16):
            active=order[offset:offset+16]
            for _ in range(8):
                if not active:
                    break
                lengths=[len(ids[i]) for i in active]
                batch=torch.tensor([ids[i]+[0]*(max(lengths)-len(ids[i])) for i in active])
                hidden=model.base_model(input_ids=batch,use_cache=False).last_hidden_state
                logits=model.get_output_embeddings()(hidden[range(len(active)),[n-1 for n in lengths]])
                probs,tokens=logits.softmax(-1).max(-1)
                keep=[]
                for i,p,t in zip(active,probs.tolist(),tokens.tolist()):
                    if p<.15 or t in stop:
                        continue
                    ids[i].append(t)
                    text=decode(ids[i])
                    if not text.startswith(prefix[i]):
                        continue
                    tail=text[len(prefix[i]):]
                    candidates[i].append(tail)
                    if len(tail)<16 and not any(c in tail for c in '。、！？!?'):
                        keep.append(i)
                active=keep
    records=[]
    for (_,ref),steps in zip(prompts,candidates):
        parts=list(blocks(steps))
        best=max(len(s) for n in [0,1,2,3,4,len(parts)] if ref.startswith(s:=''.join(parts[:n])))
        records.append(dict(parts=parts,best=best))
    return records


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('models',nargs='+')
    parser.add_argument('--report',type=Path,default=Path('build/business-screen.json'))
    args=parser.parse_args()
    groups=dict(business_groups(json.loads(Path('models/adapters/kana-business-H/business.json').read_text('utf8'))))
    prompts=groups['business']+groups['extra']
    out={}
    for name in args.models:
        rows=run(name,prompts)
        scores=[sum(r['best'] for r in rows[i:i+3]) for i in range(0,len(rows),3)]
        if not out:
            baseline=scores
        summary=dict(chars=sum(scores),extra=sum(scores[60:]),hits=sum(bool(r['best']) for r in rows),
                     shown=sum(bool(r['parts']) for r in rows),
                     interval=interval([x-y for x,y in zip(scores,baseline,strict=True)]))
        print(name,summary,flush=True)
        out[name]=dict(summary=summary,rows=rows)
        args.report.write_text(json.dumps(out,ensure_ascii=False),encoding='utf8')
        gc.collect()
