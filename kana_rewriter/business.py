"""On-device business completions. No history is retained across prompts."""
from functools import lru_cache
import re

from .core import check_cancelled


# Each bar marks a useful stopping point. Never infer a name or amount from
# another document. Only reuse a short, unambiguous value in this prompt.
_FIELD = re.compile(r'([一-龥ァ-ヶー]{2,10})(?:は|：)([一-龥ぁ-んァ-ヶーA-Za-z0-9０-９]{1,14}?)です。')
_CURRENT = re.compile(r'([一-龥ァ-ヶー]{2,10})(?:は|：)([一-龥ぁ-んァ-ヶーA-Za-z0-9０-９]{0,13})$')


def reuse(prompt):
    current = _CURRENT.search(prompt)
    if not current:
        return ()
    label, typed = current.groups()
    values = {value for key, value in _FIELD.findall(prompt[:current.start()])
              if key == label and value.startswith(typed)}
    if len(values) != 1:
        return ()
    value = values.pop()
    if len(value) <= len(typed):
        return ()
    return (value[len(typed):], 'です', '。')


@lru_cache(maxsize=1)
def phrases():
    from .phrase_completion import _patterns
    # Only use sufficiently specific polite stems. Ambiguous branches stop
    # at the last shared block, leaving the rest to the language model.
    table = {}
    for pattern in _patterns():
        stem, *parts = pattern.split('|')
        if len(stem) < 3 or not pattern.endswith(('。', '、')):
            continue
        for i, part in enumerate(parts):
            for j, char in enumerate(part):
                if len(stem) >= 4:
                    candidate = (part[j:], *parts[i+1:])
                    if stem in table and table[stem] != candidate:
                        table[stem] = ()
                    else:
                        table[stem] = candidate
                stem += char
    return table, max(map(len, table))


def formula(prompt):
    table, limit = phrases()
    for n in range(min(limit, len(prompt)), 3, -1):
        if prompt[-n:] in table:
            return table[prompt[-n:]]
    return ()


def looping(text):
    for n in range(1, min(16, len(text)//2) + 1):
        if text[-n:] != text[-2*n:-n]:
            continue
        if n >= 3 or text.endswith(text[-n:] * 3):
            return True
    return False


def predict(prompt, cancel, stream):
    check_cancelled(cancel)
    parts = reuse(prompt) or formula(prompt)
    if parts:
        value = ''
        for piece in parts:
            check_cancelled(cancel)
            value += piece
            yield value
        return
    previous = ''
    for value in stream:
        check_cancelled(cancel)
        if not value.startswith(previous):
            return
        for end in range(len(previous)+1, len(value)+1):
            if looping(prompt + value[:end]):
                return
        yield value
        previous = value
