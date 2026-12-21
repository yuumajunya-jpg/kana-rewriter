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
        # A partial word at the caret can be split differently from the
        # completed word. Only probe suffixes that could extend a vocab item.
        vocab = self.backend.get_vocab()
        self.prefixes = {}
        for word, token in vocab.items():
            if token not in data['special_ids'] and not word.startswith('▁'):
                for i in range(1, len(word)):
                    self.prefixes.setdefault(word[:i], []).append(token)
        # An exact match competes with extensions, but needs no rewriting.
        for tail, candidates in self.prefixes.items():
            if tail in vocab:
                candidates.append(vocab[tail])
        self.ending_bias = {
            vocab[word]: weight
            for weight, words in (
                (1.0, '。 ます です する しました します ません た ました いたします'),
                (1.5, 'ください'),
                (0.5, 'ね よ か る たい ない こと みる い ん は'),
                (-0.6, 'ので が 、 から けど という'),
            )
            for word in words.split() if word in vocab
        }
        self.all_special_ids = data['special_ids']
        self.config = SimpleNamespace(**data['config'])

    def extension(self, tail, logits, min_probability):
        import numpy as np
        matching = self.prefixes[tail]
        token = matching[int(logits[matching].argmax())]
        if self.backend.id_to_token(token) == tail:
            return None
        weights = np.exp(logits - logits.max())
        # Require some support before conditioning, especially for ambiguous
        # single characters. Otherwise a lone rare match always scores 100%.
        floor = 0.03 if len(tail) == 1 else 0.001
        if weights[token] < floor * weights.sum():
            return None
        if weights[token] < min_probability * weights[matching].sum():
            return None
        return token

    def encode(self, text, *, add_special_tokens):
        return self.backend.encode(text, add_special_tokens=add_special_tokens).ids

    def decode(self, ids, *, skip_special_tokens, clean_up_tokenization_spaces):
        return self.backend.decode(ids, skip_special_tokens=skip_special_tokens)


def load_predictor(cfg, path=None):
    path = path or cfg.completion_model_path
    if path.lower().endswith('.onnx'):
        from .qwen_onnx import QwenOnnx
        return QwenOnnx(path, cfg)
    if path.lower().endswith('.gguf'):
        if getattr(cfg, 'completion_minicpm_tokenizer', ''):
            from .minicpm import MiniCPM
            return MiniCPM(path, cfg)
        from .gguf_completion import GgufCompletion
        return GgufCompletion(path, cfg)
    return Rinna(path, cfg.completion_threads or cfg.inference_threads, cfg.completion_onnx_path,
                 cfg.completion_min_probability, phrases=cfg.completion_phrases)


class Rinna:
    _context_kv = None
    phrases = False
    min_probability = 0.0

    def __init__(self, path, threads=0, onnx_path='', min_probability=0.0, *, phrases=False):
        self.phrases = phrases
        self.min_probability = min_probability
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

    def _next_token(self, logits, ids, generated):
        if self.phrases and isinstance(self.tokenizer, BundledTokenizer):
            # Reduce the prior for a third cycle, allowing natural pairs.
            for token, weight in self.tokenizer.ending_bias.items():
                logits[token] += weight
            for width in range(1, min(12, len(ids) // 2) + 1):
                if ids[-width:] == ids[-2 * width:-width]:
                    logits[ids[-width]] -= 6.0
                    break
        # Only xSmall needs a nudge away from short loops. Leave the prompt
        # and the first two predictions alone. A strong repeat can still win.
        if self.config.n_layer == 6 and generated >= 2:
            recent = ids[-generated:]
            for token in set(recent[-2:]):
                logits[token] -= 1.0 + 3.0 * (recent.count(token) - 1)
        return int(logits.argmax())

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
        remaining = 8
        if isinstance(getattr(self, 'tokenizer', None), BundledTokenizer):
            # Never rewind the committed KV prefix. Evaluate each position
            # once, retaining its cache even when no extension matches.
            backend = self.tokenizer.backend
            end = len(ids)
            for cut in range(max(start + 1, end - 3), end):
                tail = ''.join(backend.id_to_token(i) for i in ids[cut:])
                if tail not in self.tokenizer.prefixes:
                    continue
                scores, cache = evaluate(start, cut, cache)
                start = cut
                token = self.tokenizer.extension(tail, scores[0], self.min_probability)
                if token is not None:
                    del ids[cut:]
                    yield token
                    remaining -= 1
                    break
        for generated in range(8 - remaining, 8):
            scores, cache = evaluate(start, len(ids), cache)
            start = len(ids)
            logits = scores[0]
            token = self._next_token(logits, ids, generated)
            if self.min_probability:
                # The largest softmax numerator is 1 after subtracting the max.
                if np.exp(logits - float(logits[token])).sum() > 1 / self.min_probability:
                    return
            yield token

    def _torch_tokens(self, ids, cancel):
        torch = self.torch
        cache = None
        with torch.inference_mode():
            for generated in range(8):
                check_cancelled(cancel)
                inputs = ids if cache is None else ids[-1:]
                output = self.model(input_ids=torch.tensor([inputs]), cache=cache,
                                    use_cache=True, logits_to_keep=1)
                check_cancelled(cancel)
                cache = output.cache if hasattr(output, 'cache') else output.past_key_values
                logits = output.logits[0, -1]
                token = self._next_token(logits, ids, generated)
                if self.min_probability and logits.float().softmax(dim=-1)[token].item() < self.min_probability:
                    return
                yield token

    def generate(self, prompt, cancel, context=''):
        if self.phrases:
            from .phrase_completion import continuation
            parts = continuation(prompt)
            if parts:
                result = ''
                for piece in parts:
                    check_cancelled(cancel)
                    result += piece
                    yield result
                return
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


def blocks(prefixes, max_chars=16):
    """Decode cumulatively so SentencePiece whitespace stays in its original position."""
    previous = ''
    for text in prefixes:
        if '\ufffd' in text:
            continue
        if not text.startswith(previous) or len(text) > max_chars or not text.isprintable():
            break
        piece = text[len(previous):]
        for i, char in enumerate(piece):
            if char in '。、！？!?':
                yield piece[:i + 1]
                return
        if not piece.strip():
            continue
        yield piece
        previous = text
        if len(text) == max_chars:
            break


def separate_punctuation(parts):
    """Keep the full completion available with Alt+Enter and add a text-only stop."""
    if 0 < len(parts) <= 4 and len(parts[-1]) > 1 and parts[-1][-1] in '。、！？!?':
        return (*parts[:-1], parts[-1][:-1], parts[-1][-1])
    return parts


class PromptWindow:
    """Keep the start of a growing suffix stable until it reaches the limit."""
    def __init__(self, initial=24, maximum=32):
        if not 0 < initial <= maximum:
            raise ValueError("Invalid prompt window")
        self.initial = initial
        self.maximum = maximum
        self.previous = ''
        self.field = None

    @classmethod
    def for_config(cls, cfg):
        if not cfg.completion_adaptive_context:
            return None
        if cfg.completion_model_path.lower().endswith('.onnx'):
            return cls()
        if getattr(cfg, 'completion_minicpm_tokenizer', '') and cfg.prediction_chars:
            return cls(max(1, cfg.prediction_chars // 2), cfg.prediction_chars)
        return None

    def select(self, field, text):
        previous = self.previous if field == self.field else ''
        self.field = field
        tail = text[-self.maximum:]
        result = tail[-self.initial:]
        if len(previous) >= self.initial and tail.endswith(previous):
            result = previous
        elif len(previous) >= self.initial:
            # Extend the old prompt, or back up within it. Never reuse text
            # without checking that it is a suffix of the actual input.
            for n in range(len(tail), self.initial - 1, -1):
                candidate = tail[-n:]
                if candidate.startswith(previous) or previous.startswith(candidate):
                    result = candidate
                    break
        self.previous = result
        return result


class PredictionCancel(threading.Event):
    """A single request owns its run options, never the next request's."""
    run_options = None

    def set(self):
        super().set()
        options = self.run_options
        if options is not None:
            options.terminate = True


class Predictions:
    """One running request and one replaceable slot. Only the UI thread calls update."""
    def __init__(self, path, wake, factory=Rinna, max_chars=16, *, split_punctuation=False):
        self.split_punctuation = split_punctuation
        self.max_chars = max_chars
        self.key = self.pending = None
        self.result = ()
        self.recent = RecentResults()
        self.cancel = PredictionCancel()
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
                self.cancel = PredictionCancel()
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
                    for piece in blocks(stream, self.max_chars):
                        result += (piece,)
                        if self.split_punctuation:
                            result = separate_punctuation(result)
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
