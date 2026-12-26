import torch, transformers
repo='LiquidAI/LFM3-1.7B-Base'
opts=dict(revision='52affabf8b04f9e77dda82287582feff984472a0',trust_remote_code=True)
tok=transformers.AutoTokenizer.from_pretrained(repo,**opts)
net=transformers.AutoModelForCausalLM.from_pretrained(repo,**opts,dtype=torch.float16,device_map='cuda',attn_implementation='sdpa')
print(net.model.layers[0],tok.encode('test'))
