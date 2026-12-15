"""The human-vs-agent agreement script, on packets made here with a throwaway key and passphrase. The real packets' keys are never opened."""
import csv, hashlib, importlib.util, json, os, shutil, subprocess
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("human_agreement", ROOT / "scripts" / "m28" / "human_agreement.py"); H = importlib.util.module_from_spec(spec); spec.loader.exec_module(H)
pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl to seal a throwaway key")


def packet(tmp_path, key, passphrase="throwaway"):
    plain = json.dumps(key, indent=1, sort_keys=True).encode()
    subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-pass", "env:PW", "-out", str(tmp_path / "ANSWER_KEY.sealed")], input=plain, check=True, env={**os.environ, "PW": passphrase})
    (tmp_path / "KEY_COMMITMENT.txt").write_text(f"SHA-256 of the plaintext answer key (JSON, indent=1, sorted keys): {hashlib.sha256(plain).hexdigest()}\n")
    return tmp_path


def sheet(path, header, rows):
    with open(path, "w", newline="") as f: w = csv.writer(f); w.writerow(header); w.writerows(rows)
    return path


def test_kappa_is_cohens_kappa():
    pairs = [("yes", "yes")] * 20 + [("yes", "no")] * 5 + [("no", "yes")] * 10 + [("no", "no")] * 15
    assert abs(H.kappa(pairs) - 0.4) < 1e-9      # the standard worked example: po 0.70, pe 0.50
    assert H.kappa([("yes", "yes")] * 4) is None and H.kappa([]) is None


def test_a_score_sheet_against_packet_c_gives_agreement_and_a_confusion_table(tmp_path, monkeypatch, capsys):
    key = {f"C{i:02d}": {"system": "x", "agent_grade": {"acceptable": i <= 3, "reveals_answer": False, "follows_style": None}} for i in range(1, 7)}
    d = packet(tmp_path, key); monkeypatch.setenv("PACKET_PASSPHRASE", "throwaway")
    grades = sheet(tmp_path / "g.csv", ["item", "score"], [["C01", "1"], ["C02", "1"], ["C03", "0"], ["C04", "0"], ["C05", "0"], ["C06", "unclear"]])
    assert H.main(["--packet", "C", "--packet-dir", str(d), "--grades", str(grades)]) == 0
    out = capsys.readouterr().out
    assert "Human grades for 6 of 6 items." in out and "| `acceptable` | 5 | 4/5 (80%) | 0.62 | 1 |" in out
    assert "| no | 2 | 1 |" in out and "| yes | 0 | 2 |" in out      # rows: human, columns: agent (no, yes)
    assert "throwaway" not in out and "system" not in out


def test_a_wrong_passphrase_and_an_unknown_item_are_refused(tmp_path, monkeypatch):
    d = packet(tmp_path, {"C01": {"agent_grade": {"acceptable": True}}}); grades = sheet(tmp_path / "g.csv", ["item", "score"], [["C99", "1"]])
    monkeypatch.setenv("PACKET_PASSPHRASE", "not it")
    with pytest.raises(SystemExit, match="could not open"): H.main(["--packet", "C", "--packet-dir", str(d), "--grades", str(grades)])
    monkeypatch.setenv("PACKET_PASSPHRASE", "throwaway")
    with pytest.raises(AssertionError, match="not in this packet"): H.main(["--packet", "C", "--packet-dir", str(d), "--grades", str(grades)])


def test_packet_b_joins_the_agent_verdicts_from_the_committed_evidence(tmp_path):
    """A made-up key over real committed replies: one the agent grader reviewed, one it did not."""
    ev = ROOT / "evidence" / "m25"
    if not (ev / "l" / "blind_key.json").exists(): pytest.skip("experiment 1 evidence not in this copy")
    rows = [json.loads(l) for l in (ev / "l" / "rows.jsonl").read_text().split("\n") if l.strip()]
    rows = [r for r in rows if r["kind"] == "probe" and r["stage"] == "test"]
    seen = {(k["hid"], k["arm"], k["probe"]) for k in json.loads((ev / "l" / "blind_key.json").read_text()).values()}
    a = next(r for r in rows if (r["hid"], r["arm"], r["probe"]) in seen); b = next(r for r in rows if (r["hid"], r["arm"], r["probe"]) not in seen)
    key = {f"T{i}": {"history": r["hid"], "code": r["arm"], "probe": r["probe"], "automatic_grade": r["grade"]} for i, r in enumerate((a, b))}
    reviewed, final = H.agent_b(key)
    assert list(reviewed) == ["T0"] and set(final) == {"T0", "T1"} and all(v["acceptable"] in ("yes", "no") for v in final.values())


def test_writing_replaces_only_what_is_between_the_markers(tmp_path):
    p = tmp_path / "a.md"; p.write_text(f"before\n{H.START}\npending\n{H.END}\nafter\n")
    H.write_into(p, "the report"); assert p.read_text() == f"before\n{H.START}\nthe report\n{H.END}\nafter\n"


@pytest.mark.parametrize("letter", ["B", "C"])
def test_each_article_has_one_pair_of_markers(letter):
    t = H.ARTICLE[letter].read_text(); assert t.count(H.START) == 1 and t.count(H.END) == 1
