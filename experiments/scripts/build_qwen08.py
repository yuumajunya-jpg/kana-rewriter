"""Generate isolated 0.8B training cells using the 2B recipe."""
from pathlib import Path
from scripts.build_qwen import build

root = Path('build/q08')


def main():
    build(root/'data.py')
    loader = Path('scripts/qwen_load.py').read_text('utf8')
    loader = loader.replace('Qwen3.5-2B-Base','Qwen3.5-0.8B-Base').replace(
        'b1485b2fa6dfa1287294f269f5fb618e03d52d7c','dc7cdfe2ee4154fa7e30f5b51ca41bfa40174e68')
    (root/'load.py').write_text('import os\nos.environ["HF_HUB_DISABLE_PROGRESS_BARS"]="1"\n'+loader, 'utf8')
    data = (root/'data.py').read_text('utf8').rsplit('tune(tok,net)',1)[0]
    select = Path('scripts/qwen_select.py').read_text('utf8').rsplit('select()',1)[0]
    for rank in (8,16,32):
        src = data.replace('screen(tok,net)', 'print("saved",step,flush=True)')
        src += '\n' + select + '\n'
        src = src.replace('/content/q',f'/content/r{rank}/q')
        src += f"Path('/content/r{rank}').mkdir(exist_ok=True)\n"
        if rank == 8:
            src += "print('baseline',len(list(points(dev))),flush=True)\ndevscore()\n"
        src += f"tune(tok,net,rank={rank})\nselect()\ntune(tok,net,mail_only=True,rank={rank})\n"
        compile(src,'train','exec')
        (root/f'train{rank}.py').write_text(src,'utf8')


if __name__ == '__main__':
    main()
