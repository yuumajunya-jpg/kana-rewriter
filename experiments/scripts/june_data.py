"""Fixed business-mail splits. PFN Japanese Mail Bench, Apache 2.0, custom task."""
import hashlib
import json
from pathlib import Path
import random
import re

REV = 'dd2c9e1a34305a3fda977b36338edf66f09b29de'


def split_mail(file):
    raw = Path(file).read_bytes()
    if hashlib.sha256(raw).hexdigest() != '79f3d83564f938a6ca05b28ded4b4a6d60b991f9aa61fbdd44dcd7a3dd91ee6f':
        raise ValueError('Unexpected PFN snapshot')
    mails = [json.loads(line)['gold_answer'] for line in raw.splitlines()]
    random.Random(931).shuffle(mails)
    seen = set()
    groups = []
    for subset in (mails[450:], mails[400:450], mails[:400]):
        group = []
        for mail in subset:
            sentences = []
            for s in re.split('(?<=。)|\n', mail):
                s = s.strip()
                if (16 <= len(s) <= 74 and s.endswith('。') and s not in seen
                        and not re.search(r'[〇○□■＠@【】［］<>（）\[\]／＊]|XX', s)):
                    seen.add(s)
                    sentences.append(s)
            group.append(sentences)
        groups.append(group)
    return groups


def points(group):
    rng = random.Random(190)
    for sentences in group:
        for s in rng.sample(sentences, min(2, len(sentences))):
            for d in (9, 5, 3, len(s)//2):
                yield '', s[:-d], s[-d:]


if __name__ == '__main__':
    test, dev, train = split_mail('models/pfnet-mail.jsonl')
    for group in (train, dev, test):
        print(sum(map(len,group)),len(list(points(group))))
