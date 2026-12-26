"""Package an LLM-jp smooth export for the existing ONNX completion engine."""
import argparse
import json
from pathlib import Path
import shutil


def bundle_tokenizer(source, dest):
    text=(source/'tokenizer.json').read_text('utf8')
    data=json.loads(text)
    special={t['id']:t['content'] for t in data['added_tokens'] if t['special']}
    if set(special)!=set(range(8)) or special[1]!='<s>' or special[2]!='</s>':
        raise ValueError('Expected the LLM-jp 3 tokenizer')
    cfg=dict(n_positions=4096,n_head=8,n_embd=512,n_layer=12,bos_token_id=1,eos_token_id=2)
    if (source/'config.json').exists():
        model = json.loads((source/'config.json').read_text('utf8'))
        cfg.update(n_embd=model['hidden_size'], n_head=model['num_attention_heads'],
                   n_layer=model['num_hidden_layers'])
        if (cfg['n_embd'], cfg['n_head'], cfg['n_layer']) not in {(512,8,12),(1024,8,16)}:
            raise ValueError('Unexpected LLM-jp dimensions')
    # The name is part of the editor's bundled tokenizer interface.
    spec=dict(tokenizer=text,special_ids=sorted(special),config=cfg)
    (dest/'rinna-tokenizer.json').write_text(json.dumps(spec,ensure_ascii=False),encoding='utf8')


def prepare(source,dest):
    import onnxruntime as ort
    graph=source/'smooth.onnx'
    session=ort.InferenceSession(str(graph),providers=['CPUExecutionProvider'])
    meta=session.get_modelmeta().custom_metadata_map
    large = meta.get('base') == 'llm-jp/llm-jp-3-440m'
    if large:
        if dest.resolve() == Path('models/onnx-business-K').resolve():
            raise ValueError('Choose a separate --dest for the 440M model')
        cfg = json.loads((source/'config.json').read_text('utf8'))
        if (cfg['hidden_size'], cfg['num_hidden_layers']) != (1024,16):
            raise ValueError('Missing 440M dimensions')
    elif meta.get('base')!='llm-jp/llm-jp-3-150m' or meta.get('variant')!='business-K':
        raise ValueError('Expected K or LLM-jp 440M')
    if meta.get('precision')!='smooth' or len(session.get_inputs())!=(18 if large else 14):
        raise ValueError('Unexpected graph format')
    dest.mkdir(exist_ok=True,parents=True)
    bundle_tokenizer(source,dest)
    shutil.copyfile(graph,dest/'smooth.onnx')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path('build/business-K'))
    parser.add_argument('--dest',type=Path,default=Path('models/onnx-business-K'))
    args=parser.parse_args()
    prepare(args.source,args.dest)
