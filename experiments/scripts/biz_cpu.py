"""Windows Q4 paired greedy benchmark with a two-second deadline."""
import json
from contextlib import closing
import time
from pathlib import Path
from os.path import commonprefix
import llama_cpp as lc
import numpy as np
from tokenizers import Tokenizer


def measure(m, tok, prompt):
    ids = tok.encode(prompt).ids
    m.reset()
    m.eval(ids[:-2])
    start = time.perf_counter()
    batch = ids[-2:]
    generated, text = [], ''
    for _ in range(24):
        m.eval(batch)
        logits = np.ctypeslib.as_array(lc.llama_get_logits_ith(m.ctx,-1),(m.n_vocab(),))
        token = int(logits.argmax())
        generated.append(token)
        candidate = tok.decode(generated)
        if time.perf_counter()-start>2:
            break
        text = candidate.split('。')[0].split('\n')[0].rstrip('�')
        if token in (1,396,220) or '。' in candidate or '\n' in candidate:
            break
        batch = [token]
    return text


if __name__=='__main__':
    test = json.loads(Path('build/biz.json').read_bytes())['test']
    tok = Tokenizer.from_file('models/minicpm5-ja/tokenizer.json')
    with open('build/biz-cpu.jsonl','w',encoding='utf8') as f:
        for tag in ('scale','office'):
            with closing(lc.Llama(model_path='models/minicpm5-ja-q4.gguf',lora_path=f'models/mini-{tag}.gguf',
                          n_threads=4,n_threads_batch=4,n_ctx=512,verbose=False)) as m:
                measure(m,tok,'本日のご相談について、')
                for group,rows in test.items():
                    total=0
                    for prompt,ref in rows:
                        out=measure(m,tok,prompt)
                        n=len(commonprefix([ref.rstrip('。'),out]))
                        total+=n
                        print(json.dumps([tag,group,out,n],ensure_ascii=False),file=f,flush=True)
                    print(tag,group,total,flush=True)

