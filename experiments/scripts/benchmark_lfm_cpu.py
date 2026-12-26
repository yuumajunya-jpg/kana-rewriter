"""Measure local CPU completion latency and throughput with llama-server."""
import argparse
import json
from pathlib import Path
import socket
from statistics import median
import subprocess
import time
import urllib.request

def trial(url, prompt):
    body = dict(prompt=prompt, stream=True, temperature=0, n_predict=8,
                ignore_eos=True, cache_prompt=False)
    req = urllib.request.Request(url+'/completion', json.dumps(body).encode(),
                                 {'Content-Type':'application/json'})
    start = time.perf_counter()
    token = first = None
    text = ''
    with urllib.request.urlopen(req, timeout=60) as response:
        for line in response:
            if not line.startswith(b'data: '):
                continue
            obj = json.loads(line[6:])
            now = (time.perf_counter()-start)*1000
            if not obj.get('stop') and token is None:
                token = now
            text += obj.get('content', '')
            if first is None and text.strip():
                first = now
            if obj.get('stop'):
                t = obj['timings']
                assert t['predicted_n'] == 8, t
                return dict(prompt=prompt, output=text, token_ms=token, visible_ms=first,
                            total_ms=now, input_tokens=t['prompt_n'], tps=t['predicted_per_second'])
    raise RuntimeError('Incomplete stream')


def bench(server, model, threads):
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port = s.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    tag = Path('build') / (model.stem+f'-t{threads}')
    with open(str(tag)+'.log','w') as log:
        proc = subprocess.Popen([server,'-m',model,'-ngl','0','-t',str(threads),'-tb',str(threads),
                                 '-c','512','-np','1','--host','127.0.0.1','--port',str(port)],
                                stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(240):
                if proc.poll() is not None:
                    raise RuntimeError(str(tag)+'.log')
                try:
                    with urllib.request.urlopen(url+'/health', timeout=.5):
                        break
                except OSError:
                    time.sleep(.25)
            trial(url,'明日の会議について')
            trial(url,'本日中にご連絡')
            lines = Path('tests/business_mail_eval.txt').read_text('utf-8-sig').splitlines()
            rows = [trial(url, s[:-8]) for s in lines if s and not s.startswith('[')]
            Path(str(tag)+'.json').write_text(json.dumps(rows, ensure_ascii=False,indent=2),'utf8')
            print(tag, len(rows))
            for key in ('input_tokens','token_ms','visible_ms','total_ms','tps'):
                values = sorted(r[key] for r in rows)
                print(key,round(median(values),2),round(values[int(.95*len(values))],2))
            print(rows[0], flush=True)
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('models', type=Path, nargs='+')
    p.add_argument('--server',type=Path,default=Path('build/llama-b13332/llama-server.exe'))
    p.add_argument('--threads',type=int,default=4)
    args = p.parse_args()
    for model in args.models:
        bench(args.server, model, args.threads)
