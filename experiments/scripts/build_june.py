"""Bundle Colab code with evaluation exclusion hashes. No private text uploaded."""
import argparse
import hashlib
import json
from pathlib import Path


def build(focus=False, broad=False, scale=False):
    def source(name):
        return Path('scripts', name+'.py').read_text('utf8')
    screen = source('screen_mail_models').split('def compare(')[0]
    data = source('june_data').split("if __name__")[0]
    corpus = source('mail_corpus').replace('def samples(', 'def templates(')
    exclude = set(Path('tests/business_mail_eval.txt').read_text('utf8').splitlines())
    exclude.update(Path('tests/completion_business_extra.txt').read_text('utf8').splitlines())
    exclude.update(json.loads(Path('models/adapters/kana-business-H/business.json').read_text('utf8'))['texts'])
    hashes = sorted(hashlib.sha256(s.encode()).hexdigest() for s in exclude)
    code = '\n'.join([screen, data, corpus, 'hashes = '+repr(hashes),
                      'focus = '+repr(focus), 'broad = '+repr(broad or scale), source('june_extra'),
                      source('june_recipe')])
    Path('build').mkdir(exist_ok=True)
    if scale:
        new = Path('tests/mail_scale_holdout.txt').read_text('utf8').splitlines()
        check = {hashlib.sha256(s.encode()).hexdigest() for s in new if s and not s.startswith('[')}
        Path('build/scale_compare.py').write_text('new_hashes = '+repr(sorted(check))+'\n'
                                                 +source('scale_compare'), 'utf8')
        code = code.split('def samples(count):')[0] + source('scale_data') + """
source=hf_hub_download(MAGPIE,'magpie-sft-v1.0.jsonl',revision=VERSION,repo_type='dataset',token=False)
forbidden=set(hashes)|{hashlib.sha256(s.encode()).hexdigest() for s in blocked|set(pool)}
corpus=collect(source,forbidden)
print('corpus',len(corpus),flush=True)
"""
    Path('build/scale_setup.py' if scale else 'build/train_june.py').write_text(code, 'utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--focus', action='store_true')
    mode.add_argument('--broad', action='store_true')
    mode.add_argument('--scale', action='store_true')
    args = parser.parse_args()
    build(args.focus, args.broad, args.scale)
