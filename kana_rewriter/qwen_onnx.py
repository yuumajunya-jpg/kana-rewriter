"""Qwen3.5 text prediction with explicit recurrent, convolution and attention states."""
from collections import deque
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from .core import check_cancelled


def unpack_rows(rows):
    """Each Q6_K block holds 256 signed values in low/high bit planes."""
    blocks = rows.reshape(-1, 210)
    low = blocks[:, :128].reshape(-1, 2, 64)
    low = np.concatenate((low & 15, low >> 4), axis=2)
    high = blocks[:, 128:192].reshape(-1, 2, 32)
    high = np.concatenate([(high >> shift) & 3 for shift in (0, 2, 4, 6)], axis=2)
    values = (low | (high << 4)).reshape(-1, 16, 16).astype(np.float32) - 32
    scales = blocks[:, 192:208].view(np.int8)
    factor = blocks[:, 208:].view('<f2').astype(np.float32)
    return (values * (scales * factor)[:, :, None]).reshape(len(rows), -1)


class QwenOnnx:
    def __init__(self, path, cfg):
        graph = Path(path)
        self.tokenizer = Tokenizer.from_file(str(graph.with_name('tokenizer.json')))
        self.eos = self.tokenizer.token_to_id('<|endoftext|>')
        if self.eos != 248044:
            raise ValueError('Expected Qwen3.5 tokenizer')
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = cfg.completion_threads or cfg.inference_threads or 4
        self.session = ort.InferenceSession(str(graph), opts, providers=['CPUExecutionProvider'])
        width = self.session.get_inputs()[0].shape[-1]
        if width not in (1024, 2048):
            raise ValueError(f'Unsupported Qwen input width: {width}')
        embedding = graph.with_name('embedding.q6')
        row_bytes = width // 256 * 210
        if embedding.stat().st_size != 248320 * row_bytes:
            raise ValueError('Q6_K embedding size does not match Qwen graph')
        self.emb = np.memmap(embedding, dtype=np.uint8, mode='r', shape=(248320, row_bytes))
        inputs = self.session.get_inputs()[4:]
        self.keys = [x.name for x in inputs]
        self.initial = [np.zeros([0 if d == 'past' else d for d in x.shape], np.float32)
                        for x in inputs]
        phase = np.arange(256, dtype='f')[:, None, None] * np.tile(1e7**(-np.arange(32, dtype='f')/32), 2)
        self.cos, self.sin = np.cos(phase), np.sin(phase)
        self.mask = np.triu(np.full((256, 256), -1e9, 'f'), 1)
        self.states = deque(maxlen=4 if cfg.completion_context_kv else 0)
        self.minimum = cfg.completion_min_probability

    def step(self, ids, offset, state, cancel):
        check_cancelled(cancel)
        end = offset + len(ids)
        feed = dict(x=unpack_rows(self.emb[ids]), cos=self.cos[offset:end],
                    sin=self.sin[offset:end], mask=self.mask[offset:end, :end])
        feed.update(zip(self.keys, state, strict=True))
        if hasattr(cancel, 'run_options'):
            options = ort.RunOptions()
            options.log_severity_level = 4  # Expected cancellations otherwise log as errors.
            cancel.run_options = options
            try:
                check_cancelled(cancel)
                logits, *state = self.session.run(None, feed, options)
            except Exception:
                check_cancelled(cancel)
                raise
            finally:
                cancel.run_options = None
        else:
            logits, *state = self.session.run(None, feed)
        check_cancelled(cancel)
        return logits[0], state

    def generate(self, prompt, cancel, context=''):
        check_cancelled(cancel)
        ids = self.tokenizer.encode(prompt, add_special_tokens=False).ids[-240:]
        if not ids:
            return
        # Only resume from actual input, never from a speculative completion.
        n, state = max(((len(p), s) for p, s in self.states
                        if len(p) < len(ids) and ids[:len(p)] == p),
                       default=(0, self.initial), key=lambda item: item[0])
        logits, state = self.step(ids[n:], n, state, cancel)
        self.states.append((ids, state))
        generated = []
        previous = ''
        for i in range(16):
            if i:
                logits, state = self.step([token], len(ids)+i-1, state, cancel)
            token = int(logits.argmax())
            if token >= self.eos or self.minimum * np.exp(logits-logits[token]).sum() > 1:
                return
            generated.append(token)
            text = self.tokenizer.decode(generated)
            if text.endswith('\ufffd'):
                continue
            if not text.startswith(previous) or text == previous or '\ufffd' in text:
                return
            yield text
            previous = text
