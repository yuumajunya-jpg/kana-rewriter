"""Streaming local base-model inference. No chat templates or remote calls."""
import ctypes
from collections import deque

from .core import check_cancelled


class PromptStates:
    """Save input states only. LFM2 needs convolution history as well as KV."""
    def __init__(self):
        self.entries = deque(maxlen=4)

    def evaluate(self, llm, ids):
        import llama_cpp as lc
        best = max(((prefix, buf) for prefix, buf in self.entries
                    if len(prefix) < len(ids) and ids[:len(prefix)] == prefix),
                   key=lambda item: len(item[0]), default=None)
        llm.reset()
        n = 0
        if best:
            prefix, buf = best
            memory = lc.llama_get_memory(llm.ctx)
            lc.llama_memory_clear(memory, True)
            if lc.llama_state_seq_set_data(llm.ctx, buf, len(buf), 0) == len(buf):
                n = llm.n_tokens = len(prefix)
                llm.input_ids[:n] = prefix
            else:
                lc.llama_memory_clear(memory, True)
                self.entries.clear()
        llm.eval(ids[n:])
        size = lc.llama_state_seq_get_size(llm.ctx, 0)
        if size:
            buf = (ctypes.c_uint8 * size)()
            if lc.llama_state_seq_get_data(llm.ctx, buf, size, 0) == size:
                self.entries.append((ids, buf))



class GgufCompletion:
    def __init__(self, path, cfg):
        from llama_cpp import Llama
        threads = cfg.completion_threads or cfg.inference_threads or 4
        self.llm = Llama(model_path=path, n_ctx=256, n_batch=256, n_threads=threads,
                         n_threads_batch=threads, verbose=False,
                         lora_path=cfg.completion_lora_path or None)
        self.states = PromptStates() if cfg.completion_context_kv else None
        self.minimum = cfg.completion_min_probability
        self.business = cfg.completion_business

    def generate(self, prompt, cancel, context=''):
        stream = self._decode(prompt, cancel)
        if self.business:
            from .business import predict
            yield from predict(prompt, cancel, stream)
        else:
            yield from stream

    def _decode(self, prompt, cancel):
        import numpy as np
        from llama_cpp import llama_get_logits_ith
        llm = self.llm
        check_cancelled(cancel)
        ids = llm.tokenize(prompt.encode(), add_bos=True, special=False)[-240:]
        if not ids:
            return
        llm.reset()
        generated = []
        previous = ''

        # Training tokenized each side of the caret independently.
        # Keep the final typed token intact, including inside a word.
        batch = ids
        for _ in range(16):
            check_cancelled(cancel)
            if batch is ids and self.states is not None:
                self.states.evaluate(llm, ids)
            else:
                llm.eval(batch)
            check_cancelled(cancel)
            logits = np.ctypeslib.as_array(llama_get_logits_ith(llm.ctx, -1), (llm.n_vocab(),))
            token = int(logits.argmax())
            if token == llm.token_eos() or self.minimum * np.exp(logits-logits[token]).sum() > 1:
                return
            generated.append(token)
            batch = [token]
            data = llm.detokenize(generated, prev_tokens=ids)
            try:
                text = data.decode()
            except UnicodeDecodeError as exc:
                if exc.reason == 'unexpected end of data':
                    continue
                return
            if not text.startswith(previous) or text == previous:
                return
            yield text
            previous = text
