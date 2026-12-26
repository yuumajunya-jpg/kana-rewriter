import json,sys
from contextlib import closing
from os.path import commonprefix
from pathlib import Path
from scripts.biz_cpu import measure, lc, Tokenizer

tag=sys.argv[1]
adapter=None if tag=="base" else f"models/mini-{tag}.gguf"
tok=Tokenizer.from_file("models/minicpm5-ja/tokenizer.json")
test=json.loads(Path("build/focus-test.json").read_bytes())
prefix="focus"
if "--rd" in sys.argv:
    test=json.loads(Path("build/mailplus-test.json").read_bytes())
    prefix="rd"
    if "--only-rd" in sys.argv:
        test={"rd":test["rd"]}
with closing(lc.Llama(model_path="models/minicpm5-ja-q4.gguf",lora_path=adapter,
                     n_threads=4,n_threads_batch=4,n_ctx=512,verbose=False)) as m, open(
                     f"build/{prefix}-{tag}.jsonl","w",encoding="utf8") as f:
    measure(m,tok,"本日のご相談について、")
    for g,rows in test.items():
        scores=[]
        for p,s in rows:
            out=measure(m,tok,p)
            n=len(commonprefix([s.rstrip("。"),out]))
            scores.append(n)
            print(json.dumps([g,p,s,out,n],ensure_ascii=False),file=f,flush=True)
        print(tag,g,sum(scores),sum(n>=6 for n in scores),flush=True)
