"""M15-MEM: exact, dependency-free input-token counter for the PINNED encoder (Qwen/Qwen3-VL-Embedding-2B @ 9f2f7e7).

Serialized input boundary (verified offline against the vLLM 0.28 source that serves :8001):
  the client posts {"model", "input": [str, ...]} to /v1/embeddings  ->  EmbeddingCompletionRequest, add_special_tokens defaults to True
  ->  each string is tokenized INDEPENDENTLY by the HF tokenizer (tokenizer.json below) and the post-processor appends <|endoftext|> (one token per text).
  No chat template is applied on this path. The per-text limit is the server's --max-model-len (8192).

So: tokens(text) = len(BPE(pretokenize(NFC(text)), with added/special tokens matched literally first)) + 1.

The implementation reads tokenizer.json, refuses any file whose sha256 differs from the pin (or whose pipeline differs from the one implemented
here), and is validated differentially against `tokenizers`/`transformers` in the vLLM venv (scripts/m15mem_tokenizer_parity.py).
No network access, no model download, no embedding request.
"""
from __future__ import annotations
import functools, json, hashlib, os, unicodedata

PINNED_MODEL = "Qwen/Qwen3-VL-Embedding-2B"
PINNED_REVISION = "9f2f7e710d6d81056aa5c0a4f04764fec6bb7bda"
PINNED_TOKENIZER_SHA256 = "def76fb086971c7867b829c23a26261e38d9d74e02139253b38aeb9df8b4b50a"
DEFAULT_PATH = os.path.expanduser(f"~/.cache/huggingface/hub/models--Qwen--Qwen3-VL-Embedding-2B/snapshots/{PINNED_REVISION}/tokenizer.json")
SERVER_MAX_LEN = 8192
_EXPECTED_SPLIT = "(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\\r\\n\\p{L}\\p{N}]?\\p{L}+|\\p{N}| ?[^\\s\\p{L}\\p{N}]+[\\r\\n]*|\\s*[\\r\\n]+|\\s+(?!\\S)|\\s+"

# Unicode White_Space (what \s means in the tokenizer's regex engine) - NOT str.isspace(), which also accepts U+001C..U+001F.
_WS = frozenset("\t\n\x0b\x0c\r \x85\xa0                　")
_CONTR = ("'s", "'t", "'re", "'ve", "'m", "'ll", "'d")


class TokenizerUnavailable(RuntimeError):
    pass


@functools.lru_cache(maxsize=None)
def _cat(c):
    k = unicodedata.category(c)[0]
    return "L" if k == "L" else ("N" if k == "N" else ("S" if c in _WS else "O"))


def _ci_eq(seg, lit):
    # (?i:...) on these ASCII literals; include the Unicode simple case folds that map onto them (U+017F long s, U+212A Kelvin is not involved).
    if len(seg) != len(lit): return False
    for a, b in zip(seg, lit):
        if a == b or a.lower() == b or (b == "s" and a == "ſ"): continue
        return False
    return True


def pretokenize(s: str) -> list[str]:
    """Exact scanner for the Qwen2 split regex (leftmost alternation, standard backtracking)."""
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]; m = 0
        if c == "'":
            for lit in _CONTR:
                if _ci_eq(s[i:i + len(lit)], lit): m = len(lit); break
        if not m:
            # [^\r\n\p{L}\p{N}]?\p{L}+
            j = i
            if c not in "\r\n" and _cat(c) not in ("L", "N") and i + 1 < n and _cat(s[i + 1]) == "L": j = i + 1
            if _cat(s[j]) == "L":
                k = j
                while k < n and _cat(s[k]) == "L": k += 1
                m = k - i
        if not m and _cat(c) == "N": m = 1
        if not m:
            # ' ?[^\s\p{L}\p{N}]+[\r\n]*'
            j = i + 1 if c == " " else i
            k = j
            while k < n and _cat(s[k]) == "O": k += 1
            if k == j and j != i:      # optional space taken but nothing follows: retry without it
                j = k = i
                while k < n and _cat(s[k]) == "O": k += 1
            if k > j:
                while k < n and s[k] in "\r\n": k += 1
                m = k - i
        if not m and c in _WS:
            k = i
            while k < n and s[k] in _WS: k += 1
            run = s[i:k]; last_nl = max(run.rfind("\r"), run.rfind("\n"))
            if last_nl >= 0: m = last_nl + 1                    # \s*[\r\n]+
            elif k == n: m = k - i                              # \s+(?!\S) at end of input
            elif k - i >= 2: m = k - i - 1                      # \s+(?!\S): give back the char adjacent to the non-space
            else: m = 1                                         # \s+
        if not m: m = 1      # unreachable for valid input (every char is L, N, S or O); defensive
        out.append(s[i:i + m]); i += m
    return out


def _bytes_to_unicode():
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("\xa1"), ord("\xac") + 1)) + list(range(ord("\xae"), ord("\xff") + 1))
    cs = bs[:]; n = 0
    for b in range(256):
        if b not in bs: bs.append(b); cs.append(256 + n); n += 1
    return dict(zip(bs, map(chr, cs)))


class EncoderTokenizer:
    def __init__(self, path: str | None = None, sha256: str | None = PINNED_TOKENIZER_SHA256):
        path = path or os.environ.get("EDUMAS_ENCODER_TOKENIZER") or DEFAULT_PATH
        try: raw = open(path, "rb").read()
        except OSError as e: raise TokenizerUnavailable(f"tokenizer file unreadable: {path}: {e}")
        got = hashlib.sha256(raw).hexdigest()
        if sha256 and got != sha256: raise TokenizerUnavailable(f"tokenizer sha256 {got} != pinned {sha256}")
        t = json.loads(raw)
        pre = t.get("pre_tokenizer") or {}; ps = pre.get("pretokenizers") or []
        ok = (t.get("normalizer") == {"type": "NFC"} and len(ps) == 2 and ps[0].get("pattern", {}).get("Regex") == _EXPECTED_SPLIT and ps[0].get("behavior") == "Isolated"
              and ps[1].get("type") == "ByteLevel" and not ps[1].get("add_prefix_space") and t["model"]["type"] == "BPE" and not t["model"].get("byte_fallback"))
        if not ok: raise TokenizerUnavailable("tokenizer pipeline differs from the implemented Qwen2 byte-level BPE")
        tail = [p for p in (t.get("post_processor") or {}).get("processors", []) if p.get("type") == "TemplateProcessing"]
        self.n_post = sum(1 for x in (tail[0]["single"] if tail else []) if "SpecialToken" in x)
        self.sha256, self.path = got, path
        self.vocab = t["model"]["vocab"]
        self.ranks = {tuple(m.split(" ", 1)) if isinstance(m, str) else tuple(m): r for r, m in enumerate(t["model"]["merges"])}
        self.added = sorted((a["content"] for a in t.get("added_tokens", [])), key=len, reverse=True)
        for a in t.get("added_tokens", []):
            if a.get("lstrip") or a.get("rstrip") or a.get("single_word"): raise TokenizerUnavailable("added-token strip flags not implemented")
        self.b2u = _bytes_to_unicode()
        self._bpe = functools.lru_cache(maxsize=200_000)(self._bpe_uncached)

    def _bpe_uncached(self, word: str) -> int:
        if word in self.vocab: return 1
        parts = list(word)
        while len(parts) > 1:
            best, bi = None, -1
            for k in range(len(parts) - 1):
                r = self.ranks.get((parts[k], parts[k + 1]))
                if r is not None and (best is None or r < best): best, bi = r, k
            if best is None: break
            a, b = parts[bi], parts[bi + 1]; merged, k = [], 0
            while k < len(parts):
                if k < len(parts) - 1 and parts[k] == a and parts[k + 1] == b: merged.append(a + b); k += 2
                else: merged.append(parts[k]); k += 1
            parts = merged
        return len(parts)

    def _segments(self, text):
        """Split on literal added tokens (split_special_tokens=False): each occurrence is ONE token."""
        i, start, n = 0, 0, len(text)
        while i < n:
            if text[i] == "<":
                for a in self.added:
                    if text.startswith(a, i):
                        if start < i: yield ("t", text[start:i])
                        yield ("a", a); i += len(a); start = i; break
                else: i += 1
            else: i += 1
        if start < n: yield ("t", text[start:])

    def count_text(self, text: str, add_special_tokens: bool = True) -> int:
        tot = 0
        for kind, seg in self._segments(text):
            if kind == "a": tot += 1; continue
            for w in pretokenize(unicodedata.normalize("NFC", seg)):
                tot += self._bpe("".join(self.b2u[b] for b in w.encode("utf-8")))
        return tot + (self.n_post if add_special_tokens else 0)

    def count_request(self, texts: list[str]) -> dict:
        per = [self.count_text(t) for t in texts]
        return {"per_text": per, "total": sum(per), "max_text": max(per) if per else 0, "tokenizer_sha256": self.sha256, "method": "exact_pinned"}


_SINGLETON: dict = {}


def get(path: str | None = None) -> EncoderTokenizer:
    key = path or os.environ.get("EDUMAS_ENCODER_TOKENIZER") or DEFAULT_PATH
    if key not in _SINGLETON: _SINGLETON[key] = EncoderTokenizer(key)
    return _SINGLETON[key]
