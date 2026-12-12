"""Replay typing through zenz with and without verified draft tokens."""
import csv
import argparse
from pathlib import Path
import statistics
import threading
import time
import sys

import llama_cpp
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kana_rewriter.core import Config, Converter

READINGS = """きょうはいいてんきなのでさんぽにいきます
らいしゅうのかいぎでかくにんするないようについて
よそくへんかんのそくどをかいぜんしたいとおもいます
おせわになっております
ごかくにんよろしくおねがいいたします
かんじへんかんのせいど
あしたはなんじにしゅうごうしますか
かいぎのしりょうをてんぷいたしました
おてすきのさいにごかくにんください
さいきんはあさばんがすずしくなってきました
ほんじつはありがとうございました
こうえんでこうえんをきく
とうきょうとっきょきょかきょく
きしゃのきしゃがきしゃできしゃした
しんしいきのかいはつ
おいしいこーひーをのみたい
ぷれびゅーがひょうじされない
でーたべーすをこうしんする
えらーがはっせいしました
きょうのよていをおしえて
しゅうまつはいっしょにでかけよう
かならずれんらくしてください
さいしんのじょうほうをおしらせします
じんこうちのうについてかんがえる
すもももももももものうち""".splitlines()

HOLDOUT = """あめがふってきたのでかさをかりた
しんかんせんのよやくをおねがいします
ごめいわくをおかけしてもうしわけございません
しゅっちょうのせいさんをすませました
らいげつのすけじゅーるをきめましょう
じょうほうしょりぎじゅつしゃしけん
とうきょうえきからあるいてじゅっぷん
しようへんこうにともなうえいきょうはんい
いじょうのないようでそうしんします
これはてすとようのにほんごのぶんしょうです
きょうははやくかえってねたいです
まいにちすこしずつれんしゅうする
つぎのでんしゃはなんじにでますか
やまださんにれんらくしてください
かくにんできしだいへんしんいたします""".splitlines()


def cases(extended):
    for index, text in enumerate(READINGS + (HOLDOUT if extended else [])):
        left = ('', '前回の打ち合わせについて、', '昨日のことですが、')[index % 3]
        right = ('。', '', 'と思います。')[index % 3]
        for end in range(2, len(text)+1):
            yield text[:end], left, right



class PreviewDraft:
    def __init__(self):
        self.start = 0
        self.previous = []

    def __call__(self, ids):
        part = ids[self.start:].tolist()
        if self.previous[:len(part)] == part:
            return np.asarray(self.previous[len(part):len(part)+4], dtype=np.intc)
        return np.empty(0, dtype=np.intc)


def make_converter(cfg, mode):
    converter = Converter(cfg)
    draft = PreviewDraft() if mode == 'draft' else None
    model = converter.llm = llama_cpp.Llama(
        model_path=cfg.model_path, n_ctx=cfg.n_ctx, n_gpu_layers=cfg.n_gpu_layers,
        kv_overrides={'tokenizer.ggml.pre': 'gpt-2'}, verbose=False,
        n_threads=1, n_threads_batch=2 if mode == 'batch2' else 1,
        draft_model=draft, logits_all=bool(draft))
    if draft:
        original = model.create_completion

        def generate(**request):
            draft.start = len(request['prompt'])
            return original(**request)

        model.create_completion = generate
    converter.convert_selection('てすと')
    return converter, draft


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--long-only', action='store_true',
                        help='Add holdout texts, draft from eight characters, omit batch2')
    extended = parser.parse_args().long_only
    config = Config.load('config.toml')
    if config.model_format != 'zenz_v3_2':
        raise ValueError('Use a zenz config')
    modes = ['base', 'draft'] if extended else ['base', 'draft', 'batch2']
    engines = {}
    rows = []
    try:
        for mode in modes:
            engines[mode] = make_converter(config, mode)
        for i, (source, left, right) in enumerate(cases(extended)):
            row = dict(source=source, left=left, right=right)
            # Rotate the first model on each keystroke to distribute system load.
            offset = i % len(modes)
            for mode in modes[offset:] + modes[:offset]:
                converter, draft = engines[mode]
                if draft and extended and len(source) < 8:
                    draft.previous = []
                cancel = threading.Event()
                t = time.perf_counter()
                try:
                    answer = converter.convert_selection(source, left, right, cancel=cancel)
                    if draft:
                        draft.previous = converter.llm.tokenize(answer.encode('utf8'), add_bos=False)
                except ValueError as exc:
                    answer = 'ERROR ' + str(exc)
                row[mode+'_ms'] = (time.perf_counter()-t)*1000
                row[mode] = answer
            rows.append(row)
    finally:
        for converter, _ in engines.values():
            converter.llm.close()

    output = Path('build/zenz_long.csv' if extended else 'build/zenz_paired.csv')
    output.parent.mkdir(exist_ok=True)
    with output.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for mode in modes:
        delays = sorted(row[mode+'_ms'] for row in rows)
        print(mode, len(rows), 'median', statistics.median(delays), 'p95', delays[int(.95*len(rows))],
              'changes', sum(row[mode] != row['base'] for row in rows),
              'errors', sum(row[mode].startswith('ERROR ') for row in rows),
              'faster', sum(row[mode+'_ms'] < row['base_ms'] for row in rows))


if __name__ == '__main__':
    main()
