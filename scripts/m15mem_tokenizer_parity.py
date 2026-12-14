"""M15-MEM: offline differential validation of edumas.encoder_tokens against the reference stack that vLLM uses.
Run with the vLLM venv (has tokenizers + transformers):  HF_HUB_OFFLINE=1 <vllm-venv>/bin/python scripts/m15mem_tokenizer_parity.py [--out FILE]
Reference = transformers.AutoTokenizer(<pinned snapshot>, local_files_only).encode(text, add_special_tokens=True), i.e. the call made by
vLLM's EmbeddingCompletionRequest path. No network, no embedding request."""
import argparse, glob, json, os, random, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.setdefault("HF_HUB_OFFLINE", "1"); os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
from edumas import encoder_tokens as et
from transformers import AutoTokenizer

def corpus(seed=15):
    r = random.Random(seed); out = []
    root = os.path.join(os.path.dirname(__file__), "..")
    for p in sorted(glob.glob(f"{root}/src/edumas/**/*.py", recursive=True) + glob.glob(f"{root}/tests/*.py") + glob.glob(f"{root}/reports/**/*.md", recursive=True))[:400]:
        try: s = open(p, encoding="utf-8").read()
        except Exception: continue
        for k in range(0, min(len(s), 40000), 1500): out.append(s[k:k + r.randint(1, 3000)])
    pools = ["abc XYZ", "0123456789", " \t\n\r\x0b\x0c", "'s't're've'm'll'd'S'T'RE", ".,;:!?()[]{}<>-_=+*/\\|\"`~@#$%^&", "éüñçßøåÆŒ", "中文字符数学函数导数", "日本語のテキスト", "한국어",
             "Ελληνικά Кириллица עברית العربية", "∫∑√π≤≥≠∞", "😀👍🏽🧮", "  　​  ", "<|endoftext|><|im_start|><|im_end|>", "é Å ﬁ Ⅳ ½ ²", "ſs K", "\x1c\x1d\x1e\x1f\x00\x7f"]
    for _ in range(6000):
        out.append("".join(r.choice(r.choice(pools)) for _ in range(r.randint(0, 80))))
    out += ["", " ", "\n", "  \n  x", "x  ", "a\r\n\r\nb", "  \t hello", "don't It'S I'LL", "x=1+2;\n\n\ty", "1234567", "hello<|endoftext|>world", "<|im_start|>user\nhi<|im_end|>"]
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out"); a = ap.parse_args()
    t0 = time.time(); mine = et.EncoderTokenizer(et.DEFAULT_PATH)
    ref = AutoTokenizer.from_pretrained(os.path.dirname(et.DEFAULT_PATH), local_files_only=True)
    texts = corpus(); bad = []; tot = 0
    for s in texts:
        a1 = mine.count_text(s); b1 = len(ref.encode(s, add_special_tokens=True)); tot += b1
        if a1 != b1: bad.append({"text": s[:200], "mine": a1, "ref": b1})
    byte_bound_ok = all(len(s.encode()) + 2 >= len(ref.encode(s, add_special_tokens=True)) for s in texts)
    res = {"model": et.PINNED_MODEL, "revision": et.PINNED_REVISION, "tokenizer_sha256": mine.sha256, "post_specials_per_text": mine.n_post,
           "reference": f"transformers {__import__('transformers').__version__} / tokenizers {__import__('tokenizers').__version__} AutoTokenizer.encode(add_special_tokens=True)",
           "n_texts": len(texts), "ref_tokens": tot, "mismatches": len(bad), "examples": bad[:10], "byte_bound_is_upper_bound": byte_bound_ok, "seconds": round(time.time() - t0, 1)}
    s = json.dumps(res, indent=1, ensure_ascii=False); print(s)
    if a.out: open(a.out, "w").write(s + "\n")
    sys.exit(1 if bad else 0)

main()
