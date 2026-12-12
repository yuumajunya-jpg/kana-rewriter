"""Greedy zenz v3.2 xSmall decoding for graphs from the local exporter."""
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from .core import check_cancelled


class ZenzOnnx:
    def __init__(self, path, threads):
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads or 1
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(path, options, providers=['CPUExecutionProvider'])
        meta = self.session.get_modelmeta().custom_metadata_map
        if 'zenz.tokenizer' not in meta:
            raise ValueError('zenz用のトークナイザーがONNXモデルにありません')
        self.tokenizer = Tokenizer.from_str(meta['zenz.tokenizer'])
        # The checkpoint's config says 2, but the trained vocabulary uses
        # <s> = 2 and </s> = 3. Derive the terminator from the vocabulary.
        self.eos = self.tokenizer.token_to_id('</s>')
        if self.eos != 3 or self.tokenizer.get_vocab_size() != 6000:
            raise ValueError('zenzの終端トークンが不正です')

    def complete(self, prompt, limit, cancel):
        ids = self.tokenizer.encode(prompt, add_special_tokens=False).ids
        if not 0 < len(ids) < 1024:
            raise ValueError('zenzの入力トークン数が範囲外です')
        cache = [np.empty((2, 1, 8, 0, 64), dtype=np.float32)] * 6
        start = 0
        output = []
        for _ in range(min(limit, 1024 - len(ids))):
            check_cancelled(cancel)
            feed = {f'past{i}': layer for i, layer in enumerate(cache)}
            feed['ids'] = np.asarray([ids], dtype=np.int64)
            feed['positions'] = np.arange(start, start + len(ids), dtype=np.int64)[None]
            logits, *cache = self.session.run(None, feed)
            check_cancelled(cancel)
            if not np.isfinite(logits).all():
                raise ValueError('zenzの推論結果に非有限値が含まれています')
            start += len(ids)
            token = int(logits[0].argmax())
            if token == self.eos:
                text = self.tokenizer.decode(output, skip_special_tokens=False)
                if '\ufffd' in text:
                    raise ValueError('zenzの変換結果を復号できません')
                return {'choices': [{'text': text, 'finish_reason': 'stop'}]}
            if token < 4:
                raise ValueError('zenzが予期しない特殊トークンを生成しました')
            output.append(token)
            ids = [token]
        raise ValueError('AIの出力が正常に完了しなかったため中止しました')
