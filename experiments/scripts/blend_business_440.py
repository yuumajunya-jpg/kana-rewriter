"""Interpolate two merged LoRA updates exactly by composing their factors."""
from pathlib import Path
import json
import torch
from safetensors.torch import load_file, save_file


def blend(a, b, dest):
    cfg = json.loads((a/'adapter_config.json').read_text())
    if cfg != json.loads((b/'adapter_config.json').read_text()):
        raise ValueError('Mismatched LoRA configuration')
    meta = json.loads((a/'metadata.json').read_text())
    other = json.loads((b/'metadata.json').read_text())
    if meta['revision'] != other['revision'] or cfg['r'] != 16 or cfg['lora_alpha'] != 32:
        raise ValueError('Expected matching rank-16 inputs')
    left, right = [load_file(p/'adapter_model.safetensors') for p in (a,b)]
    if left.keys() != right.keys():
        raise ValueError('Mismatched layers')
    # At rank 32, alpha/r is 1 instead of 2. Concatenation yields half of each update.
    weights = {k:torch.cat([left[k],right[k]],dim=0 if k.endswith('lora_A.weight') else 1)
               for k in left}
    dest.mkdir(exist_ok=True,parents=True)
    save_file(weights,str(dest/'adapter_model.safetensors'))
    cfg['r'] = 32
    meta.update(variant='440-blend',parents=[meta['variant'],other['variant']])
    for name,data in [('adapter_config',cfg),('metadata',meta)]:
        (dest/(name+'.json')).write_text(json.dumps(data,indent=2))


if __name__ == '__main__':
    blend(Path('build/adapter440repeat'),Path('build/adapter440stop'),Path('build/adapter440blend'))
