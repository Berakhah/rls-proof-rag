"""Write clinic/night-shift.pdf: a text PDF built by hand, so no PDF library is needed to make it.

    python app/sample_corpus/make_pdf.py
"""
from pathlib import Path

LINES = [
    "Night shift handover",
    "The night shift handover happens at 19:00 in the nurses station.",
    "The charge nurse signs the night shift handover log for every patient.",
    "Open tasks are written on the board before the day team leaves.",
]


def make_pdf(lines: list[str]) -> bytes:
    body = "BT /F1 11 Tf 72 720 Td 14 TL " + " ".join(f"({line}) '" for line in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(body)} >>\nstream\n{body}\nendstream",
            ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
             "/Resources << /Font << /F1 3 0 R >> >> /Contents 4 0 R >>")]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


if __name__ == "__main__":
    (Path(__file__).parent / "clinic" / "night-shift.pdf").write_bytes(make_pdf(LINES))
