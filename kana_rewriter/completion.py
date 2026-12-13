"""Local, cancellable next-token prediction. No editor or Windows dependencies."""
from dataclasses import dataclass
import logging
import os
import threading
import time

from .core import check_cancelled, ConversionCancelled, RecentResults


@dataclass(frozen=True)
class Caret:
    target: tuple
    tid: int
    subscription: int
    generation: int
    identity: int
    left: str
    x: int
    y: int

    @property
    def key(self):
        # Scrolling moves the popup without triggering a new prediction.
        return self.target, self.tid, self.subscription, self.generation, self.identity, self.left


@dataclass(frozen=True)
class Choice:
    target: tuple
    tid: int
    tick: int
    source: str
    left: str
    replacement: str
    caret: Caret | None = None


def left_context(text, limit):
    return text.replace('\r\n', '\n').replace('\r', '\n')[-limit:] if limit else ''


def quantize_cpu(model, torch):
    """Use packed int8 linear layers for GPT-2's transposed Conv1D weights."""
    from transformers.pytorch_utils import Conv1D
    if torch.backends.quantized.engine == 'none':
        return model
    # Build replacements separately to leave the original usable on unsupported CPUs.
    layers = []
    for parent in model.modules():
        for name, layer in parent.named_children():
            if isinstance(layer, Conv1D):
                linear = torch.nn.Linear(*layer.weight.shape, device='meta')
                linear.weight = torch.nn.Parameter(layer.weight.T.contiguous())
                linear.bias = layer.bias
            elif isinstance(layer, torch.nn.Linear):
                linear = layer
            else:
                continue
            layers.append((parent, name, linear))
    packed = torch.ao.quantization.quantize_dynamic(
        torch.nn.ModuleList([layer for _, _, layer in layers]), {torch.nn.Linear},
        dtype=torch.qint8, inplace=True)
    for (parent, name, _), layer in zip(layers, packed):
        setattr(parent, name, layer)
    return model


class BundledTokenizer:
    """Read the exported rinna tokenizer without loading a training framework."""
    def __init__(self, file):
        import json
        from types import SimpleNamespace
        from tokenizers import Tokenizer
        data = json.loads(file.read_text(encoding='utf-8'))
        self.backend = Tokenizer.from_str(data['tokenizer'])
        self.all_special_ids = data['special_ids']
        self.config = SimpleNamespace(**data['config'])

    def encode(self, text, *, add_special_tokens):
        return self.backend.encode(text, add_special_tokens=add_special_tokens).ids

    def decode(self, ids, *, skip_special_tokens, clean_up_tokenization_spaces):
        return self.backend.decode(ids, skip_special_tokens=skip_special_tokens)


class Rinna:
    _context_kv = None

    def __init__(self, path, threads=0, onnx_path=''):
        from pathlib import Path
        threads = threads or min(4, os.cpu_count() or 1)
        bundled = Path(path) / 'rinna-tokenizer.json'
        if onnx_path and bundled.is_file():
            self.tokenizer = BundledTokenizer(bundled)
            self.config = self.tokenizer.config
        else:
            from transformers import AutoTokenizer, AutoConfig
            self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, use_fast=False)
            self.tokenizer.do_lower_case = True
            if onnx_path:
                self.config = AutoConfig.from_pretrained(path, local_files_only=True)
        self.session = None
        if onnx_path:
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.intra_op_num_threads = threads
            options.inter_op_num_threads = 1
            self.session = ort.InferenceSession(onnx_path, options, providers=['CPUExecutionProvider'])
            return

        import torch
        from transformers import AutoModelForCausalLM
        torch.set_num_threads(threads)
        self.torch = torch
        self.model = AutoModelForCausalLM.from_pretrained(
            path, local_files_only=True, use_safetensors=True).eval()
        self.config = self.model.config

        try:
            self.model = quantize_cpu(self.model, torch)
        except (AttributeError, RuntimeError, ImportError, ValueError):
            logging.getLogger(__name__).warning('8ビット量子化を利用できないため通常精度で予測します')

    def _onnx_tokens(self, ids, cancel, context_ids=()):
        import numpy as np
        cfg = self.config
        shape = (2, 1, cfg.n_head, 0, cfg.n_embd // cfg.n_head)
        cache = [np.empty(shape, dtype=np.float32)] * cfg.n_layer

        def evaluate(start, end, layers):
            check_cancelled(cancel)
            feed = {f'past{i}': layer for i, layer in enumerate(layers)}
            feed['ids'] = np.asarray([ids[start:end]], dtype=np.int64)
            feed['positions'] = np.arange(start, end, dtype=np.int64)[None]
            scores, *present = self.session.run(None, feed)
            check_cancelled(cancel)
            return scores, present

        start = 0
        if context_ids:
            # Run the committed prefix separately, even on a cache miss.
            start = len(context_ids)
            if self._context_kv is None or self._context_kv[0] != context_ids:
                _, cache = evaluate(0, start, cache)
                self._context_kv = context_ids, cache
            else:
                cache = self._context_kv[1]
        for _ in range(8):
            scores, cache = evaluate(start, len(ids), cache)
            start = len(ids)
            yield int(scores[0].argmax())

    def _torch_tokens(self, ids, cancel):
        torch = self.torch
        cache = None
        with torch.inference_mode():
            for _ in range(8):
                check_cancelled(cancel)
                inputs = ids if cache is None else ids[-1:]
                output = self.model(input_ids=torch.tensor([inputs]), cache=cache,
                                    use_cache=True, logits_to_keep=1)
                check_cancelled(cancel)
                cache = output.cache if hasattr(output, 'cache') else output.past_key_values
                yield int(output.logits[0, -1].argmax())

    def generate(self, prompt, cancel, context=''):
        tokenizer, config = self.tokenizer, self.config
        tokens = tokenizer.encode(prompt, add_special_tokens=False)
        ids = [config.bos_token_id] + tokens[-(config.n_positions - 9):]
        stop = set(tokenizer.all_special_ids) | {config.bos_token_id, config.eos_token_id}

        def decode():
            return tokenizer.decode(ids, skip_special_tokens=True, clean_up_tokenization_spaces=False)

        prefix = decode()
        if self.session is not None:
            stable = []
            if context and prompt.startswith(context) and len(tokens) == len(ids) - 1:
                # SentencePiece may merge across the boundary. Preserve the
                # full prompt's tokenization and always evaluate its last ID.
                left = tokenizer.encode(context, add_special_tokens=False)
                common = os.path.commonprefix([left, tokens[:-1]])
                if common:
                    stable = [config.bos_token_id] + common
            stream = self._onnx_tokens(ids, cancel, stable)
        else:
            stream = self._torch_tokens(ids, cancel)
        for token in stream:
            if token in stop:
                break
            ids.append(token)
            decoded = decode()
            if not decoded.startswith(prefix):
                break
            yield decoded[len(prefix):]


def blocks(prefixes):
    """Decode cumulatively so SentencePiece whitespace stays in its original position."""
    previous = ''
    for text in prefixes:
        if '\ufffd' in text:
            continue
        if not text.startswith(previous) or len(text) > 12 or not text.isprintable():
            break
        piece = text[len(previous):]
        if not piece.strip():
            continue
        yield piece
        previous = text
        if any(c in piece for c in '。、！？!?') or len(text) == 12:
            break


class Predictions:
    """One running request and one replaceable slot. Only the UI thread calls update."""
    def __init__(self, path, wake, factory=Rinna):
        self.key = self.pending = None
        self.result = ()
        self.recent = RecentResults()
        self.cancel = threading.Event()
        self.condition = threading.Condition()
        self.closed = False
        self.wake = wake
        self.thread = threading.Thread(target=self._run, args=(path, factory),
                                       name='rinna', daemon=True)
        self.thread.start()

    def update(self, key, prompt='', context=''):
        with self.condition:
            if key != self.key:
                self.cancel.set()
                self.cancel = threading.Event()
                cache_key = (prompt, context) if context else prompt
                cached = self.recent.get(cache_key) if key is not None else None
                self.key, self.result = key, cached or ()
                self.pending = None
                if key is not None and cached is None:
                    self.pending = (prompt, context, cache_key, self.cancel)
                    self.condition.notify()
            return self.result

    def close(self):
        with self.condition:
            self.closed = True
            self.cancel.set()
            self.condition.notify()
        self.thread.join(timeout=1)

    def _run(self, path, factory):
        log = logging.getLogger(__name__)
        model = None
        load_delay = 0.25
        # Warm up immediately. After a load failure, retry only on demand.
        while True:
            if model is None:
                try:
                    model = factory(path)
                except Exception:
                    log.exception('続き予測モデルの読み込みに失敗しました')
                    with self.condition:
                        self.condition.wait_for(lambda: self.closed, timeout=load_delay)
                        self.condition.wait_for(lambda: self.closed or self.pending)
                        if self.closed:
                            return
                    load_delay = min(5, load_delay * 2)
                    continue
            with self.condition:
                self.condition.wait_for(lambda: self.closed or self.pending)
                if self.closed:
                    return
                prompt, context, cache_key, cancel = self.pending
                self.pending = None
            for attempt in range(2):
                try:
                    check_cancelled(cancel)
                    started = time.perf_counter()
                    result = ()
                    stream = (model.generate(prompt, cancel, context) if context
                              else model.generate(prompt, cancel))
                    for piece in blocks(stream):
                        result += (piece,)
                        with self.condition:
                            check_cancelled(cancel)
                            # A retry starts at token one. Keep the displayed
                            # prefix and its hotkeys stable while it catches up.
                            if len(result) <= len(self.result):
                                if self.result[:len(result)] != result:
                                    break
                                continue
                            self.result = result
                        self.wake()
                    else:
                        with self.condition:
                            check_cancelled(cancel)
                            if result and result == self.result:
                                self.recent.put(cache_key, result)
                    log.debug('続き予測: %.1fms / %dブロック',
                              (time.perf_counter() - started) * 1000, len(result))
                    break
                except ConversionCancelled:
                    break
                except Exception:
                    log.warning('続き予測に失敗しました', exc_info=True)
                    if attempt or cancel.wait(0.08):
                        break
