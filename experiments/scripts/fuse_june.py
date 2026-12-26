"""Merge the June adapter into a private copy, retaining each GGUF tensor type."""
import ctypes as c
from pathlib import Path
import shutil
import gguf
import numpy as np
from kana_rewriter.core import Config


def weights():
    cfg = Config.load('config.june-avg.toml')
    adapter = gguf.GGUFReader(cfg.completion_lora_path)
    factors = {t.name: t.data.astype('f') for t in adapter.tensors}
    alpha = adapter.fields['adapter.lora.alpha'].contents()
    for t in gguf.GGUFReader(cfg.completion_model_path).tensors:
        w = gguf.dequantize(t.data, t.tensor_type)
        if t.name+'.lora_a' in factors:
            a, b = [factors.pop(t.name+'.lora_'+k) for k in 'ab']
            w += (alpha/a.shape[0]) * (b @ a)
        yield t, w
    assert not factors


if __name__ == '__main__':
    import llama_cpp
    quant = c.CDLL(str(Path(llama_cpp.__file__).parent/'lib/ggml-base.dll')).ggml_quantize_chunk
    quant.argtypes = [c.c_int, c.c_void_p, c.c_void_p, c.c_int64, c.c_int64, c.c_int64, c.c_void_p]
    quant.restype = c.c_size_t
    out = Path('build/june-fused.gguf')
    tmp = out.with_suffix('.partial')
    shutil.copyfile(Config.load('config.june-avg.toml').completion_model_path, tmp)
    count = 0
    with tmp.open('r+b') as f:
        for t, w in weights():
            if '.ffn_' not in t.name or w.ndim != 2:
                continue
            dst = np.empty_like(t.data)
            w = np.ascontiguousarray(w, dtype='f')
            size = quant(t.tensor_type.value, w.ctypes.data, dst.ctypes.data, 0, *w.shape, None)
            assert size == dst.nbytes
            f.seek(t.data_offset)
            f.write(dst.tobytes())
            count += 1
    assert count == 48
    tmp.replace(out)
