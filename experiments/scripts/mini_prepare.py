"""Prepare adjacent PFN passages and Colab setup without editor content."""
import json
import random
import re
from pathlib import Path
from scripts.june_data import split_mail
from scripts.mail_corpus import samples

if __name__ == '__main__':
    src = Path('models/pfnet-mail.jsonl')
    test, dev, _ = split_mail(src)
    exclude = set(sum(test+dev, []))
    mails = [json.loads(line)['gold_answer'] for line in src.read_bytes().splitlines()]
    random.Random(931).shuffle(mails)
    pairs = []
    for mail in mails[:400]:
        parts = re.split('(?<=。)', mail)
        for a,b in zip(parts, parts[1:]):
            a = a.strip().split('\n')[-1]
            b = b.strip()
            if (a not in exclude and b not in exclude and b.endswith('。')
                    and 10 <= len(a) <= 85 and 12 <= len(b) <= 85
                    and not re.search(r'[〇○□■＠@【】［］<>（）「」＊#*]|XX|\n',a+b)):
                pairs.append([a,b])
    old = json.loads(Path('build/lfm3-fit.json').read_bytes())
    data = dict(pairs=pairs, dev=old['dev'], synthetic=list(samples(2000)))
    print('adjacent PFN',len(pairs))
    Path('build/mini-mail.json').write_text(json.dumps(data,ensure_ascii=False),'utf8')
    code = '\n'.join(Path('scripts',f+'.py').read_text('utf8') for f in ['mini_load','scale_data'])
    Path('build/mini_setup.py').write_text(code + """
from huggingface_hub import hf_hub_download
source=hf_hub_download(MAGPIE,'magpie-sft-v1.0.jsonl',revision=VERSION,repo_type='dataset',token=False)
print(source)
""",'utf8')
