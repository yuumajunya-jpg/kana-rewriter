"""Evaluate both selected LoRAs on the original 192 cases using the same FP16 fusion."""
import json
import re
import numpy as np
from huggingface_hub import hf_hub_download
from safetensors import safe_open


@torch.inference_mode()
def evaluate(tag):
    safefile = hf_hub_download(repo,'model.safetensors',revision=opts['revision'],local_files_only=True)
    with safe_open(safefile,framework='pt') as base, np.load('/content/mini-'+tag+'.npz') as data:
        for i,layer in enumerate(net.model.layers):
            for p in ['gate','up','down']:
                key = f'blk.{i}.ffn_{p}.weight.lora_'
                a,b = [torch.tensor(data[key+s],device='cuda',dtype=torch.float32) for s in 'ab']
                original = base.get_tensor(f'model.layers.{i}.mlp.{p}_proj.weight').to('cuda',dtype=torch.float16)
                getattr(layer.mlp,p+'_proj').weight.copy_(original.float()+2*(b@a))
    net.eval()
    tok.padding_side='left'
    for length in (128,512):
        out = []
        for i in range(0,len(test),12):
            x = tok([p[-length:] for p,_ in test[i:i+12]],padding=True,return_tensors='pt').to('cuda')
            result = net.generate(input_ids=x.input_ids,attention_mask=x.attention_mask,
                use_cache=True,do_sample=False,num_beams=1,num_return_sequences=1,
                max_new_tokens=24,eos_token_id=[tok.eos_token_id,396,220],pad_token_id=tok.pad_token_id)
            out.extend(re.split('[。\\n]',s,maxsplit=1)[0] for s in tok.batch_decode(
                result[:,x.input_ids.shape[1]:],skip_special_tokens=True))
        print(tag,length,len(out),flush=True)
        yield out


outcomes = {name:list(evaluate(name)) for name in ('long','short')}
json.dump(outcomes,open('/content/long-results.json','w'),ensure_ascii=False)
