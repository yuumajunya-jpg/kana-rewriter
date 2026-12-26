"""Compare raw Japanese continuations on a local llama.cpp CPU server."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import os
import time
import urllib.request


PROMPTS = [
    '見積書の送付期限は金曜です。お手数ですが、',
    '見積書の送付期限は月曜です。お手数ですが、',
    '昨日ご依頼いただいた資料が完成しました。',
    '今週は出張でオフィスに戻れないため、',
    '雨が降ってきたから、駅まで迎えに行くよ。着いたら',
    '設定を変更しても画面にはすぐに反映されません。変更を反映するには',
]


def probe(base, prompt, tokenizer=None):
    def post(route, **data):
        return urllib.request.urlopen(urllib.request.Request(
            base + route, data=json.dumps(data).encode(),
            headers={'Content-Type': 'application/json'}), timeout=120)

    with post('/tokenize', content=prompt, add_special=True) as r:
        ids = json.load(r)['tokens']
    if tokenizer and ids != tokenizer.encode(prompt).ids:
        raise ValueError((prompt, ids, tokenizer.encode(prompt).ids))
    # Simulate having already read all but the last two input tokens.
    with post('/completion', prompt=ids[:-2], n_predict=1, cache_prompt=True, temperature=0) as r:
        json.load(r)
    start = time.perf_counter()
    chunks = []
    with post('/completion', prompt=ids, n_predict=32, temperature=0, stream=True,
              cache_prompt=True, stop=['。', '\n'], repeat_penalty=1.0) as r:
        for line in r:
            if not line.startswith(b'data: '):
                continue
            item = json.loads(line[6:])
            elapsed = round((time.perf_counter() - start) * 1000)
            if item.get('content'):
                chunks.append((elapsed, item['content']))
            if item.get('stop'):
                return dict(prompt=prompt, tokens=len(ids), evaluated=item['timings']['prompt_n'],
                            text=''.join(c for _, c in chunks), chunks=chunks, ms=elapsed,
                            stop=item.get('stopping_word'))
    raise RuntimeError('Incomplete response')


def main(model, adapter=None, test=False, adjacent=False, quality=False, interactive=False, fresh=False):
    tokenizer = None
    if 'minicpm5' in model.stem.lower():
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file('models/minicpm5-ja/tokenizer.json')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    tag = Path('build') / ('pause-' + (adapter or model).stem + ('-test' if test else ''))
    rows = (json.loads(Path('build/lfm3-test.json').read_bytes()) if test
            else [(p, '') for p in PROMPTS])
    if adjacent:
        tag = Path(str(tag)+'-adjacent')
        rows = json.loads(Path('build/mini-held.json').read_bytes())
    if quality:
        tag = Path(str(tag)+'-quality')
        rows = [pair for split in ('fresh','held') for pair in
                json.loads(Path(f'build/quality-{split}.json').read_bytes())]
    if fresh:
        tag = Path(str(tag)+'-fresh')
        rows = json.loads(Path('build/quality-fresh.json').read_bytes())
    if interactive:
        tag = Path(str(tag)+'-interactive')
    with open(os.devnull if interactive else str(tag)+'.log', 'w') as log:
        proc = subprocess.Popen(['build/llama-b13332/llama-server.exe', '-m', model,
                                 '-ngl', '0', '-t', '4', '-tb', '4', '-c', '512', '-np', '1',
                                 '--host', '127.0.0.1', '--port', str(port), '--no-webui',
                                 *(['--lora', adapter] if adapter else [])],
                                stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(240):
                if proc.poll() is not None:
                    raise RuntimeError(str(tag)+'.log')
                try:
                    with urllib.request.urlopen(base+'/health', timeout=1):
                        break
                except OSError:
                    time.sleep(.25)
            if interactive:
                print('カーソルまでの文章を入力してください。空行で終了します。', flush=True)
                for line in sys.stdin:
                    prompt = line.rstrip('\r\n')
                    if not prompt:
                        break
                    if len(tokenizer.encode(prompt).ids) not in range(4, 470):
                        print('4〜469トークンの文章を入力してください。', flush=True)
                        continue
                    row = probe(base, prompt, tokenizer)
                    print(row['text'] + ('。' if row['stop']=='。' else ''), flush=True)
                return
            with open(str(tag)+'.jsonl', 'w', encoding='utf8') as out:
                for prompt, ref in rows:
                    row = probe(base, prompt, tokenizer)
                    row['ref'] = ref
                    print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
                    print(row['evaluated'], row['ms'], repr(row['text']), flush=True)
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('model', type=Path)
    parser.add_argument('--adapter', type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--test', action='store_true')
    group.add_argument('--adjacent', action='store_true')
    group.add_argument('--quality', action='store_true')
    group.add_argument('--interactive', action='store_true')
    group.add_argument('--fresh', action='store_true')
    args = parser.parse_args()
    if args.interactive and 'minicpm5' not in args.model.stem.lower():
        parser.error('--interactive requires MiniCPM5')
    main(args.model, args.adapter, args.test, args.adjacent, args.quality, args.interactive, args.fresh)
