"""B2: every text read and write names UTF-8, so a report with an en dash decodes on any OS."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_read_text_and_write_text_names_utf8():
    missing = []
    for folder in ("app", "rlsproof"):
        for path in sorted((ROOT / folder).glob("*.py")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                # Method calls only: a bare read_text(...) is this package's own helper, which names the encoding itself.
                if (".read_text(" in line or ".write_text(" in line) and 'encoding="utf-8"' not in line:
                    missing.append(f"{path.relative_to(ROOT)}:{number}")
    assert missing == []
