"""Load the pinned Japanese CPT checkpoint on Colab T4."""
import torch
import transformers
repo = 'nazunaex/MiniCPM5-2B-ja-cpt-v1'
opts = dict(revision='35cae0cfd295d36dc3116a8c1128f4cbb1250542')
tok = transformers.AutoTokenizer.from_pretrained(repo, **opts)
net = transformers.AutoModelForCausalLM.from_pretrained(
    repo, **opts, dtype=torch.float16, device_map='cuda', attn_implementation='sdpa')
print(net.model.layers[0], tok.encode('test'))
