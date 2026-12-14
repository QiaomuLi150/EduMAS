"""Blind label-agreement sheet for the reviewer: 30 test messages, no developer labels. Written locally (contains student text)."""
import hashlib, json
from pathlib import Path
D = Path(__file__).resolve().parents[2] / "data/edupersonal/m25e"
cases = [c for c in json.loads((D / "local/cases.json").read_text()) if c["split"] == "test"]
pick = sorted(cases, key=lambda c: hashlib.sha256(("labelcheck" + c["id"]).encode()).hexdigest())[:30]
sheet = [{"id": c["id"], "context": c["context"], "message": c["message"], "your_labels": {"attempt": [], "unsure": [], "confusion": False, "understood": False, "help": False, "preference": False}} for c in pick]
(D / "local/label_check_sheet.json").write_text(json.dumps(sheet, indent=1, ensure_ascii=False)); print(len(sheet))
