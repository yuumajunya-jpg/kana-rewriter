"""Replay adjacent keystrokes and compare prefix checkpoints and merged weights."""
import ctypes
from dataclasses import replace
import json
from pathlib import Path
import sys
import llama_cpp as lc
from scripts.benchmark_mail import evaluate, Config, load_predictor, lines


def checkpoints(llm, lag=False):
    saved = []
    original = llm.eval
    stats = []
    def run(ids):
        if llm.n_tokens:
            return original(ids)
        n = 0
        for prefix, buf in reversed(saved):
            if len(prefix) < len(ids) and ids[:len(prefix)] == prefix:
                lc.llama_memory_clear(lc.llama_get_memory(llm.ctx), True)
                size = lc.llama_state_seq_set_data(llm.ctx, buf, len(buf), 0)
                if size != len(buf):
                    raise RuntimeError('restore failed')
                n = llm.n_tokens = len(prefix)
                llm.input_ids[:n] = prefix
                break
        end = max(n, len(ids)-2) if lag else len(ids)
        if end == n:
            stats.append((n,len(ids),0))
            return original(ids[n:])
        original(ids[n:end])
        size = lc.llama_state_seq_get_size(llm.ctx, 0)
        buf = (ctypes.c_uint8 * size)()
        if lc.llama_state_seq_get_data(llm.ctx, buf, size, 0) != size:
            raise RuntimeError('save failed')
        saved.append((ids[:end], buf))
        if end < len(ids):
            original(ids[end:])
        del saved[:-4]
        stats.append((n,len(ids),size))
    llm.eval = run
    return stats


if __name__ == '__main__':
    cfg = Config.load('config.june-avg.toml')
    cases = [('',s[:-d],s[-d:]) for s in list(lines('tests/mail_scale_holdout.txt'))[::5]
             for d in range(10,2,-1)]
    for mode in sys.argv[1:]:
        if mode not in {"base","reuse","lag-reuse","fused","fused-reuse"}:
            raise ValueError(mode)
        c = replace(cfg,completion_model_path='build/june-fused.gguf',completion_lora_path='') if mode.startswith('fused') else cfg
        m = load_predictor(c)

        stats = checkpoints(m.llm, "lag" in mode) if mode.endswith('reuse') else []
        evaluate(m, [('', 'ご連絡いただき', 'ありがとうございます。')], c)
        stats.clear()
        rows = evaluate(m,cases,c)
        Path('build/speed-'+mode+'.json').write_text(json.dumps([rows,stats], ensure_ascii=False),'utf8')
        print(mode,len(rows),sum(r['best'] for r in rows),flush=True)
        m.llm.close()


