"""Fetch the pinned public LFM2.5-JP quantization and verify before use."""
from concurrent.futures import ThreadPoolExecutor
import argparse
from http.client import IncompleteRead
import hashlib
from pathlib import Path
import time
from urllib.request import Request, urlopen

NAME = 'LFM2.5-1.2B-JP-Q4_K_M.gguf'
URL = ('https://huggingface.co/LiquidAI/LFM2.5-1.2B-JP-GGUF/resolve/'
       '170ae1cecf0e74b0b25bd704047160fba9f613c6/' + NAME)
SHA = '608beed14e975a4edd8932c42ac3e64cf1c97da4ee2c5f2c7b6bfbcdb1a90680'
SIZE = 730895296
CHUNK = 6 * 1024**2


def fetch(start):
    end = min(start+CHUNK, SIZE)-1
    for attempt in range(4):
        try:
            req = Request(URL, headers={'Range': f'bytes={start}-{end}'})
            with urlopen(req, timeout=90) as response:
                if response.headers.get('Content-Range') != f'bytes {start}-{end}/{SIZE}':
                    raise ValueError('Invalid HTTP range')
                data = response.read()
                if len(data) != end-start+1:
                    raise ValueError('Incomplete response')
                return data
        except (OSError, ValueError, IncompleteRead):
            if attempt == 3:
                raise
            time.sleep(2**attempt)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--june', action='store_true')
    if parser.parse_args().june:
        NAME = 'LFM2.5-1.2B-JP-202606-Q4_K_M.gguf'
        URL = ('https://huggingface.co/LiquidAI/LFM2.5-1.2B-JP-202606-GGUF/resolve/'
               '448ba3f7d408c2f5c32cec8038612f7c1ed9f054/' + NAME)
        SHA = '23d4d4060cb06463563f6e8644bbbc7d1cb0bfe4cf21d5edf3ccc6f515fd44bb'
        SIZE = 730894624
    dest = Path('models', NAME)
    dest.parent.mkdir(exist_ok=True)
    if dest.exists():
        with dest.open('rb') as file:
            if hashlib.file_digest(file, 'sha256').hexdigest() != SHA:
                raise FileExistsError(dest)
    else:
        tmp = dest.with_suffix('.part')
        digest = hashlib.sha256()
        with ThreadPoolExecutor(8) as pool, tmp.open('wb') as file:
            for data in pool.map(fetch, range(0, SIZE, CHUNK)):
                digest.update(data)
                file.write(data)
                print(file.tell(), '/', SIZE, flush=True)
        if digest.hexdigest() != SHA:
            raise ValueError('SHA-256 mismatch')
        tmp.rename(dest)
    print(SHA, dest)
