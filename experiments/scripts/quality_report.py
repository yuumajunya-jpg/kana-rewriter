"""Summarize timed prefixes and explicit value reuse on separate test sets."""
import re
import sys
import json
from pathlib import Path
from scripts.lfm3_report import score

SLOTS = re.compile('(?:今週の|来週の)?[月火水木金土日]曜日|市民ホール|南改札|研修室|午前九時|午後二時|午後三時|十時半|七時|十八時|正午|提案書|領収書|申請用紙|写真|原稿')


def report(model):
    rows = [json.loads(s) for s in Path(f'build/pause-{model}-quality.jsonl').read_bytes().splitlines()]
    tests = [p for k in ('fresh','held') for p in json.loads(Path(f'build/quality-{k}.json').read_bytes())]
    assert [[r['prompt'],r['ref']] for r in rows]==tests
    for group in (rows[:96],rows[:96:2],rows[1:96:2],rows[96:]):
        print(model,score(group))
    for ms in (2000,100000):
        def matches(row):
            wanted = set(SLOTS.findall(row['ref']))
            assert wanted
            output = ''.join(c for t,c in row['chunks'] if t<=ms)
            return set(SLOTS.findall(output)) == wanted
        print('slot match',ms,sum(map(matches,rows[96:])))


if __name__ == '__main__':
    for model in sys.argv[1:]:
        report(model)
