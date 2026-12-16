import io
import json

import psycopg
import pytest
from pypdf import PdfWriter

from app import ingest
from app.corpus import USERS, chunk
from app.db import connect, create_database, scalar
from app.ingest import IngestError, add_people, ingest_file, read_text, title_of

ALICE, BOB = USERS["alice"][0], USERS["bob"][0]


@pytest.fixture(scope="module")
def db():
    create_database("rlsp_ingest_test")
    with connect("rlsp_ingest_test") as conn:
        add_people(conn)
        yield conn


def test_long_paragraph_is_split_without_losing_words():
    text = " ".join(f"word{i}" for i in range(400))
    pieces = chunk(text)
    assert len(pieces) > 1 and all(len(p) <= 600 for p in pieces)
    assert " ".join(pieces).split() == text.split()


def test_short_paragraphs_are_packed_as_before():
    assert chunk("one\n\ntwo") == ["one\n\ntwo"]


def test_markdown_title_and_text(tmp_path):
    p = tmp_path / "a.md"
    p.write_text("# Staff handbook\n\nThe clinic opens at 07:30.", encoding="utf-8")
    assert title_of(read_text(p), p) == "Staff handbook"


def test_unsupported_type_is_refused(tmp_path):
    p = tmp_path / "a.docx"
    p.write_bytes(b"x")
    with pytest.raises(IngestError, match="unsupported"):
        read_text(p)


def test_pdf_without_text_is_refused(tmp_path):
    w = PdfWriter()
    w.add_blank_page(612, 792)
    buf = io.BytesIO()
    w.write(buf)
    p = tmp_path / "scan.pdf"
    p.write_bytes(buf.getvalue())
    with pytest.raises(IngestError, match="no text"):
        read_text(p)


def test_owner_must_be_a_member_of_the_tenant(db, tmp_path):
    p = tmp_path / "a.md"
    p.write_text("# T\n\ntext", encoding="utf-8")
    with pytest.raises(IngestError, match="not a member"):
        ingest_file(db, p, tenant=1, owner=BOB, groups=["everyone"])


def test_ingest_writes_document_and_sections(db, tmp_path):
    p = tmp_path / "a.md"
    p.write_text("# Dock rules\n\nVests on the dock.\n\nNo stacking above the red line.", encoding="utf-8")
    doc = ingest_file(db, p, tenant=2, owner=BOB, groups=[])
    assert db.execute("select title, acl_groups, owner_id from documents where id = %s", (doc,)).fetchone() \
        == ("Dock rules", [], BOB)
    assert scalar(db, f"select count(*) from document_sections where document_id = {doc} and tenant_id = 2") >= 1


def test_a_failed_file_leaves_nothing(db, tmp_path, monkeypatch):
    p = tmp_path / "a.md"
    p.write_text("# T\n\ntext", encoding="utf-8")
    before = scalar(db, "select count(*) from documents")
    monkeypatch.setattr(ingest, "chunk", lambda text: ["fine", "bad \x00 byte"])
    with pytest.raises(psycopg.DataError):
        ingest_file(db, p, tenant=1, owner=ALICE, groups=["everyone"])
    assert scalar(db, "select count(*) from documents") == before


def test_load_corpus_follows_the_manifest(db, tmp_path):
    (tmp_path / "x.md").write_text("# X\n\nalpha", encoding="utf-8")
    (tmp_path / "manifest.json").write_text(json.dumps(
        [{"path": "x.md", "tenant": 1, "owner": "alice", "groups": ["clinical"]}]), encoding="utf-8")
    ids = ingest.load_corpus(db, tmp_path)
    assert db.execute("select acl_groups from documents where id = %s", (ids["x.md"],)).fetchone() == (["clinical"],)


@pytest.mark.parametrize("make", ["encrypted", "broken", "empty"])
def test_unreadable_pdf_gives_a_clear_error(tmp_path, make):
    path = tmp_path / f"{make}.pdf"
    if make == "encrypted":
        w = PdfWriter()
        w.add_blank_page(100, 100)
        w.encrypt("secret")
        w.write(path)
    else:
        path.write_bytes(b"%PDF-1.4\nnot a pdf" if make == "broken" else b"")
    with pytest.raises(IngestError, match=f"{make}.pdf: cannot read this PDF"):
        read_text(path)
