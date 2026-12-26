"""Change only the earlier topic. Both prompts have identical last 32 characters."""
from pathlib import Path
import json
from statistics import median

from scripts.benchmark_context import Predictor, PrefixCache, predict, replay
from scripts.train_context_lora import ROOT

PAIRS = ['自転車 自動車', '電子書籍 電子時計', '冷蔵庫 冷凍庫', '入場券 入館証',
         '図書館 図工室', '新幹線 新聞紙', '会議室 会計ソフト', '整理券 整備記録',
         '音声認識 音楽配信', '空港 空調', '運動場 運転席', '販売店 販促品',
         '給湯器 給水機', '登山道 登録票', '座席表 座標軸', '手帳 手袋']
MIDDLES = ['について話し合いました。詳しいことは後でお伝えしますが、ここではひとまず',
           'が気になっている。ほかにも気になるものはいろいろあるけれど、一番気になるのは',
           'の件で先ほどお電話した者です。お忙しいところ申し訳ありませんが、もう一度']


def pairs():
    for pair in PAIRS:
        a,b = pair.split()
        for mid in MIDDLES:
            prompts = [('昨日は'+n+mid+n[0],n[1:]) for n in (a,b)]
            assert prompts[0][0][-32:] == prompts[1][0][-32:]
            yield prompts


def run(mode):
    path = Path('models/onnx-llmjp-extended') if mode=='A' else ROOT/mode
    model = Predictor(path/'smooth.onnx',2)
    records = []
    for pair in pairs():
        for a,b in pair:
            cache = PrefixCache()
            predict(model,a[:-2],cache)
            text = ''.join(predict(model,a,cache)[0])
            records.append(dict(prompt=a,expected=b,prediction=text,hit=text.startswith(b)))
    (ROOT/(mode+'-pairs.json')).write_text(json.dumps(records,ensure_ascii=False),encoding='utf8')
    passages = [s for s in Path('tests/completion_context.txt').read_text('utf-8-sig').splitlines()
                if s and not s.startswith('[')]
    rows = [r for t in passages for r in replay(model,t,32,64,True)]
    print(mode, sum(r['hit'] for r in records),
          sum(x['hit'] and y['hit'] for x,y in zip(records[::2],records[1::2])),
          sum(r['best'] for r in rows),
          [round(median(r[k] for r in rows),2) for k in ('first','total')],flush=True)


if __name__ == '__main__':
    for mode in 'ABCDE':
        run(mode)
