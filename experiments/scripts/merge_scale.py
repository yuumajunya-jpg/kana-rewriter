"""Average two rank-8 LoRA deltas exactly. Keep alpha 16, double rank."""
from pathlib import Path
import numpy as np
from scripts.export_mail_adapter import export


def merge(left, right):
    if set(left) != set(right):
        raise ValueError('Mismatched adapter keys')
    return {key: np.concatenate([left[key],right[key]], axis=0 if key.endswith('.lora_a') else 1)
            for key in left}


if __name__ == '__main__':
    path = Path('build/mail-half.npz')
    with np.load('models/mail-all.npz') as a, np.load('models/mail-scale-late.npz') as b:
        np.savez(path, **merge(a,b))
    export(path, Path('models/mail-half.gguf'), rank=16)
