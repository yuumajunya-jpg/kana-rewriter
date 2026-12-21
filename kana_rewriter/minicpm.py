"""Local MiniCPM5 continuation using the tokenizer from the Japanese checkpoint."""

from .core import check_cancelled


class MiniCPM:
    def __init__(self, path, cfg):
        from llama_cpp import Llama
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(cfg.completion_minicpm_tokenizer)
        threads = cfg.completion_threads or 4
        self.llm = Llama(model_path=path, lora_path=cfg.completion_lora_path or None,
                         n_ctx=512, n_batch=64, n_threads=threads,
                         n_threads_batch=threads, verbose=False)
        self.limit = cfg.prediction_chars
        self.reuse = cfg.completion_context_kv
        self.minimum = cfg.completion_min_probability
        self.previous = []

    def _window(self, ids):
        # Leave space to extend a long field without evicting the first
        # cached token on every keystroke. Match only the current input.
        body = ids[1:]
        if len(body) > 320:
            start = len(body) - 320
            if self.reuse and len(self.previous) >= 320:
                for i in range(max(0, len(body)-487), start+1):
                    if body[i:i+64] == self.previous[:64]:
                        start = i
                        break
            body = body[start:]
        self.previous = body
        return ids[:1] + body

    def _prefill(self, ids, cancel):
        llm = self.llm
        # eval removes the KV suffix starting at n_tokens. Replay at least
        # the final token to get fresh logits, including after a backspace.
        n = 0
        if self.reuse:
            while n < min(llm.n_tokens, len(ids)-1) and llm.input_ids[n] == ids[n]:
                n += 1
        llm.n_tokens = n
        for i in range(n, len(ids), 32):
            check_cancelled(cancel)
            llm.eval(ids[i:i+32])

    def generate(self, prompt, cancel, context=''):
        import numpy as np
        from llama_cpp import llama_get_logits_ith

        check_cancelled(cancel)
        if not prompt.strip():
            return
        ids = self.tokenizer.encode(prompt[-self.limit:] if self.limit else prompt).ids
        if len(ids) < 2:
            return
        self._prefill(self._window(ids), cancel)
        generated = []
        llm = self.llm
        for i in range(24):
            check_cancelled(cancel)
            if i:
                llm.eval(generated[-1:])
                check_cancelled(cancel)
            logits = np.ctypeslib.as_array(llama_get_logits_ith(llm.ctx, -1), (llm.n_vocab(),))
            token = int(logits.argmax())
            if token in (1, 396, 220, llm.token_eos()):
                return
            if self.minimum and self.minimum * np.exp(logits-logits[token]).sum() > 1:
                return
            generated.append(token)
            text = self.tokenizer.decode(generated)
            if '\n' in text or '\r' in text:
                return
            if text and '\ufffd' not in text:
                yield text
