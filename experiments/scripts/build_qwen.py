"""Create the training cell with public samples and only hashes of excluded sentences."""
from pathlib import Path
import hashlib
import json


def build(output='build/qtrain.py'):
    def src(name):
        return Path('scripts', name+'.py').read_text('utf8')

    excluded = set()
    for file in ['business_mail_eval', 'completion_business_extra', 'mail_scale_holdout']:
        excluded.update(Path('tests',file+'.txt').read_text('utf8').splitlines())
    excluded.update(json.loads(Path('models/adapters/kana-business-H/business.json').read_text('utf8'))['texts'])
    hashes = sorted(hashlib.sha256(s.encode()).hexdigest() for s in excluded)
    screen = src('screen_mail_models').split('@torch.inference_mode()')[1].split('def compare(')[0]
    sampling = src('june_recipe').split('test, dev, training = ')[1].split('def train_mail(')[0]
    code = '\n'.join([
        'from huggingface_hub import hf_hub_download',
        'import os, torch',
        '@torch.inference_mode()'+screen,
        src('june_data').split('if __name__')[0],
        src('mail_corpus').replace('def samples(', 'def templates('),
        src('june_extra'),
        f'hashes = set({hashes!r})',
        'focus, broad = False, True',
        'test, dev, training = '+sampling,
        src('qwen_train'),
    ])
    compile(code,'qtrain.py','exec')
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_text(code, 'utf8')


if __name__ == '__main__':
    build()
