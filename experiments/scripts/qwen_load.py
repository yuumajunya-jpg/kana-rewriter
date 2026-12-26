import os
os.environ["HF_HUB_DISABLE_XET"]="1"
os.environ["HF_HUB_DOWNLOAD_TIMEOUT"]="120"
import torch,transformers
print(torch.cuda.get_device_name(),transformers.__version__,flush=True)
from transformers import AutoTokenizer, AutoModelForCausalLM
name="Qwen/Qwen3.5-2B-Base"
opts=dict(revision="b1485b2fa6dfa1287294f269f5fb618e03d52d7c",token=False)
tok=AutoTokenizer.from_pretrained(name,**opts)
net=AutoModelForCausalLM.from_pretrained(name,dtype=torch.float16,**opts).cuda().eval()
print(type(net),net.config.num_hidden_layers,tok.encode("よろしく"),flush=True)
