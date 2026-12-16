"""Pack local Qwen3.5 Q4_K_M matrices for ORT MatMulNBits, in bounded memory."""
import json
from pathlib import Path
import gguf
import numpy as np
from kana_rewriter.core import Config

cfg=Config.load('config.qwen-finish.toml')
root=Path('build/qwen-ort')
root.mkdir(exist_ok=True)


def pack(cfg=cfg, root=root):
    index={}
    with (root/'matrices.bin').open('wb') as stream:
        for t in gguf.GGUFReader(cfg.completion_model_path).tensors:
            if t.data.ndim!=2 or t.tensor_type.name=='F32':
                continue
            rows,cols=map(int,t.shape[::-1])
            start=stream.tell()
            scales=np.empty((rows,cols//32),'f')
            for i in range(0,rows,512):
                w=gguf.dequantize(t.data[i:i+512],t.tensor_type).reshape(-1,cols//32,32)
                low,high=w.min(-1),w.max(-1)
                s=np.where(-low>high,-low, -high)/8
                s[s==0]=1
                scales[i:i+512]=s
                q=np.clip(np.rint(w/s[...,None])+8,0,15).astype('uint8')
                stream.write((q[:,:,::2] | (q[:,:,1::2]<<4)).tobytes())
            stream.write(scales.tobytes())
            index[t.name]=[start,rows,cols]
            print(t.name,stream.tell(),flush=True)
    (root/'index.json').write_text(json.dumps(index))


if __name__=='__main__':
    pack()
