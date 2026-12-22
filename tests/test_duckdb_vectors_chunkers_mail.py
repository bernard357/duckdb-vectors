"""The mail chunker turns mailboxes into one document per message."""

import base64
import email
import email.policy
import mailbox
import sys
import threading
import time
from email.message import EmailMessage
from pathlib import Path

import pytest

from duckdb_vectors.chunkers.composite import CompositeChunker
from duckdb_vectors.chunkers.mail import (
    MailChunker,
    MailSupportError,
    _html_to_text,
)
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.locator import local_path
from duckdb_vectors.store import VectorStore

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "mail"


def _chunks(path: Path, chunker: MailChunker | None = None) -> list:
    return list((chunker or MailChunker()).chunk_file(path))


def _keys(chunks: list) -> list[str]:
    return [chunk.metadata["mail"]["key"] for chunk in chunks]


def _message(subject: str, body: str, message_id: str | None = None) -> EmailMessage:
    message = EmailMessage()
    message["From"] = "Alice Martin <alice@example.com>"
    message["To"] = "Bob Stone <bob@example.com>"
    message["Date"] = "Tue, 15 Dec 2026 09:30:00 +0100"
    message["Subject"] = subject
    if message_id:
        message["Message-ID"] = message_id
    message.set_content(body)
    return message


def _mbox_with(path: Path, messages: list[EmailMessage]) -> Path:
    box = mailbox.mbox(str(path), create=True)
    box.lock()
    try:
        for message in messages:
            box.add(message)
        box.flush()
    finally:
        box.unlock()
        box.close()
    return path


def test_mail_formats_are_claimed():
    chunker = MailChunker()
    assert chunker.handles(FIXTURES / "plain.eml")
    assert chunker.handles(FIXTURES / "mailbox.mbox")
    assert chunker.handles(FIXTURES / "Maildir" / "cur" / "1702000002.M2P2.example")
    assert chunker.handles(FIXTURES / "Maildir" / "new" / "1702000001.M1P1.example")
    assert not chunker.handles(FIXTURES / "Maildir" / "dovecot-uidlist")
    assert not chunker.handles(FIXTURES / "Maildir" / "subscriptions")
    assert not chunker.handles(FIXTURES / "README.md")


def test_fixture_names_are_valid_on_windows():
    """Git cannot check out the repository on Windows with any other name."""
    names = [path.name for path in FIXTURES.parent.rglob("*")]
    assert [name for name in names if set(name) & set('<>:"|?*\\')] == []


@pytest.mark.skipif(sys.platform == "win32", reason="':' is refused in file names")
def test_maildir_message_with_flags_is_claimed(tmp_path):
    for folder in ("cur", "new", "tmp"):
        (tmp_path / folder).mkdir()
    path = tmp_path / "cur" / "1702000002.M2P2.example:2,S"
    source = FIXTURES / "Maildir" / "cur" / "1702000002.M2P2.example"
    path.write_bytes(source.read_bytes())
    assert MailChunker().handles(path)
    chunks = _chunks(path)
    assert [chunk.metadata["mail"]["subject"] for chunk in chunks] == ["Maildir reply"]


def test_extensionless_mbox_is_sniffed(tmp_path):
    path = tmp_path / "Inbox"
    path.write_bytes((FIXTURES / "mailbox.mbox").read_bytes())
    assert MailChunker().handles(path)
    assert [chunk.metadata["mail"]["subject"] for chunk in _chunks(path)] == [
        "Offsite logistics",
        "From the archive",
        "Newsletter",
    ]


def test_eml_yields_one_document_with_its_envelope():
    chunks = _chunks(FIXTURES / "plain.eml")
    assert len(set(_keys(chunks))) == 1
    mail = chunks[0].metadata["mail"]
    assert mail["from"] == "alice@example.com"
    assert mail["from_name"] == "Alice Martin"
    assert mail["to"] == ["bob@example.com"]
    assert mail["subject"] == "Quarterly planning offsite"
    assert mail["message_id"] == "offsite-1@example.com"
    assert mail["date"] == "2026-12-15T09:30:00+01:00"
    assert mail["part"] == "body"
    assert chunks[0].metadata["document"]["title"] == "Quarterly planning offsite"
    assert [chunk.position for chunk in chunks] == list(range(len(chunks)))


def test_plain_text_is_preferred_over_html():
    chunks = _chunks(FIXTURES / "alternative.eml")
    text = " ".join(chunk.text for chunk in chunks)
    assert "approved" in text
    assert "rejected" not in text


def test_html_only_body_is_converted():
    chunks = _chunks(FIXTURES / "html-only.eml")
    text = " ".join(chunk.text for chunk in chunks)
    assert "Release notes" in text
    assert "The parser handles HTML bodies." in text
    assert "tracker" not in text


def test_html_conversion_keeps_block_boundaries():
    assert _html_to_text("<p>one</p><p>two</p>") == "one\n\ntwo"
    assert _html_to_text("<ul><li>first</li><li>second</li></ul>") == (
        "- first\n- second"
    )


def test_mbox_yields_one_document_per_message():
    chunks = _chunks(FIXTURES / "mailbox.mbox")
    assert _keys(chunks)[0] == "mbox-1@example.com"
    assert _keys(chunks)[2] == "mbox-3@example.com"
    # a message without a Message-ID gets a deterministic fallback
    assert _keys(chunks)[1]
    assert [chunk.metadata["mail"]["subject"] for chunk in chunks] == [
        "Offsite logistics",
        "From the archive",
        "Newsletter",
    ]


def test_appending_to_mbox_keeps_the_earlier_ids(tmp_path):
    path = _mbox_with(
        tmp_path / "box.mbox",
        [_message("first", "one", "<first@example.com>")],
    )
    before = [chunk.chunk_id for chunk in _chunks(path)]
    box = mailbox.mbox(str(path))
    box.lock()
    try:
        box.add(_message("second", "two", "<second@example.com>"))
        box.flush()
    finally:
        box.unlock()
        box.close()
    after = _chunks(path)
    assert [chunk.chunk_id for chunk in after][: len(before)] == before
    assert "second@example.com" in _keys(after)
    assert len({chunk.chunk_id for chunk in after}) == len(after)


def test_duplicate_message_ids_do_not_collide(tmp_path):
    path = _mbox_with(
        tmp_path / "dupes.mbox",
        [
            _message("same", "first body", "<same@example.com>"),
            _message("same", "second body", "<same@example.com>"),
        ],
    )
    chunks = _chunks(path)
    assert len({chunk.metadata["mail"]["key"] for chunk in chunks}) == 2
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)


def test_malformed_message_does_not_abort_the_archive(monkeypatch):
    original = MailChunker._message_chunks

    def flaky(self, run, message, key):
        if "Newsletter" in str(message.get("Subject", "")):
            raise ValueError("boom")
        yield from original(self, run, message, key)

    monkeypatch.setattr(MailChunker, "_message_chunks", flaky)
    chunker = MailChunker()
    chunks = _chunks(FIXTURES / "mailbox.mbox", chunker)
    assert chunker.messages_skipped == 1
    assert [chunk.metadata["mail"]["subject"] for chunk in chunks] == [
        "Offsite logistics",
        "From the archive",
    ]


def test_an_archive_that_cannot_be_opened_is_reported_unreadable(tmp_path, monkeypatch):
    """An archive without a suffix is recognised by its first line."""
    path = _mbox_with(tmp_path / "inbox", [_message("one", "body", "<one@a.example>")])
    original = Path.open

    def refuse(self, *args, **kwargs):
        if self == path:
            raise OSError(5, "Input/output error", str(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", refuse)
    chunker = MailChunker()
    assert list(chunker.chunk_folder(tmp_path)) == []
    assert chunker.unread == ["inbox"]


def test_a_read_error_inside_an_archive_makes_it_unreadable(tmp_path, monkeypatch):
    _mbox_with(tmp_path / "box.mbox", [_message("one", "body", "<one@a.example>")])

    def refuse(self, key, from_=False):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(mailbox.mbox, "get_bytes", refuse)
    chunker = MailChunker()
    assert list(chunker.chunk_folder(tmp_path)) == []
    assert chunker.unread == ["box.mbox"]


def _damaged(subject: str, message_id: str | None = None) -> EmailMessage:
    """A message whose body names a charset that does not exist."""
    message = _message(subject, "unreadable now", message_id)
    message.replace_header("Content-Type", 'text/plain; charset="no-such-charset"')
    return message


@pytest.fixture
def archive(tmp_path):
    """A store that indexed the messages one, two and three of ``box.mbox``."""
    docs = tmp_path / "docs"
    docs.mkdir()
    _rewrite(docs, [_message(n, f"{n} body", f"<{n}@a.example>") for n in _NAMES])
    store = VectorStore(db_path=str(tmp_path / "idx.duckdb"), backend="hashing")
    index_folder(store, docs, chunker=MailChunker())
    yield store, docs
    store.close()


_NAMES = ("one", "two", "three")


def _rewrite(docs: Path, messages: list[EmailMessage]) -> None:
    (docs / "box.mbox").unlink(missing_ok=True)
    _mbox_with(docs / "box.mbox", messages)


def _texts(store: VectorStore) -> set[str]:
    return {chunk.text.strip() for chunk in store.list_vectors()}


@pytest.mark.parametrize("composite", [False, True])
@pytest.mark.parametrize("workers", [1, 16])
def test_a_damaged_message_keeps_its_chunks(archive, workers, composite):
    """The other messages are still refreshed, and a deleted one is pruned."""
    store, docs = archive
    _rewrite(
        docs,
        [
            _message("one", "one changed", "<one@a.example>"),
            _damaged("two", "<two@a.example>"),
        ],
    )
    chunker = MailChunker()
    walker = CompositeChunker([chunker]) if composite else chunker
    report = index_folder(store, docs, chunker=walker, workers=workers)
    assert _texts(store) == {"one changed", "two body"}
    assert report.pruned == 1
    assert report.skipped == {"unreadable": 1}
    assert [(item.path, item.reason) for item in report.skipped_files] == [
        ("box.mbox", "unreadable")
    ]
    _rewrite(docs, [_message("one", "one changed", "<one@a.example>")])
    report = index_folder(store, docs, chunker=walker, workers=workers)
    assert _texts(store) == {"one changed"}
    assert report.skipped == {}


def test_a_damaged_attachment_keeps_its_chunks(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    original = (FIXTURES / "attachment.eml").read_bytes()
    (docs / "a.eml").write_bytes(original)
    store = VectorStore(db_path=str(tmp_path / "idx.duckdb"), backend="hashing")
    index_folder(store, docs, chunker=MailChunker())
    before = {chunk.chunk_id for chunk in store.list_vectors()}
    assert any(":attachment:" in chunk_id for chunk_id in before)
    message = email.message_from_bytes(original, policy=email.policy.default)
    for part in message.walk():
        if part.get_content_type() == "application/pdf":
            part.set_payload(base64.b64encode(b"%PDF-1.4 truncated").decode())
    (docs / "a.eml").write_bytes(message.as_bytes())
    report = index_folder(store, docs, chunker=MailChunker())
    assert {chunk.chunk_id for chunk in store.list_vectors()} == before
    assert report.skipped == {"unreadable": 1}
    store.close()


def test_a_message_that_cannot_be_identified_keeps_the_archive(archive, monkeypatch):
    """Nothing says which stored message is the damaged one."""
    store, docs = archive
    original = mailbox.mbox.get_bytes

    def flaky(self, key, from_=False):
        if key == 1:
            raise ValueError("boom")
        return original(self, key, from_)

    monkeypatch.setattr(mailbox.mbox, "get_bytes", flaky)
    report = index_folder(store, docs, chunker=MailChunker())
    assert _texts(store) == {"one body", "two body", "three body"}
    assert report.pruned == 0
    assert [item.path for item in report.skipped_files] == ["box.mbox"]


def test_a_damaged_message_with_a_repeated_id_keeps_the_archive(archive):
    """The key of a repeated id depends on the content, which has changed."""
    store, docs = archive
    first = _message("one", "one body", "<one@a.example>")
    _rewrite(docs, [first, _message("one", "copy body", "<one@a.example>")])
    index_folder(store, docs, chunker=MailChunker())
    assert _texts(store) == {"one body", "copy body"}
    _rewrite(docs, [first, _damaged("one", "<one@a.example>")])
    index_folder(store, docs, chunker=MailChunker())
    assert _texts(store) == {"one body", "copy body"}


def test_a_damaged_message_does_not_renumber_the_next_ones(tmp_path, monkeypatch):
    """A message without an id is keyed on its place in the archive."""
    path = _mbox_with(tmp_path / "box.mbox", [_message(n, n) for n in _NAMES])
    before = _keys(_chunks(path))
    original = mailbox.mbox.get_bytes

    def flaky(self, key, from_=False):
        if key == 0:
            raise ValueError("boom")
        return original(self, key, from_)

    monkeypatch.setattr(mailbox.mbox, "get_bytes", flaky)
    assert _keys(_chunks(path)) == before[1:]


def test_large_mail_file_is_not_subject_to_the_text_cap(tmp_path):
    path = _mbox_with(
        tmp_path / "box.mbox", [_message("one", "body", "<one@example.com>")]
    )
    chunker = MailChunker()
    chunker.configure(WalkRules(max_file_bytes=10))
    assert chunker.files(tmp_path) == [path]
    assert chunker.skipped == {}


def test_attachments_are_delegated_and_attributed():
    chunks = _chunks(FIXTURES / "attachment.eml")
    body = [chunk for chunk in chunks if chunk.metadata["mail"]["part"] == "body"]
    attached = [
        chunk for chunk in chunks if chunk.metadata["mail"]["part"] == "attachment"
    ]
    assert body and attached
    summary = body[0].metadata["mail"]["attachments"]
    assert {(item["name"], item["indexed"]) for item in summary} == {
        ("board-pack.pdf", True),
        ("data.bin", False),
    }
    pdf = attached[0]
    assert pdf.metadata["mail"]["attachment"]["name"] == "board-pack.pdf"
    assert pdf.metadata["mail"]["attachment"]["indexed"] is True
    assert pdf.metadata["mail"]["attachment"]["page"] == 1
    assert pdf.metadata["mail"]["key"] == body[0].metadata["mail"]["key"]
    assert "board" in pdf.text.lower()
    assert all(
        chunk.metadata["mail"]["key"] == body[0].metadata["mail"]["key"]
        for chunk in attached
    )


def test_attachment_indexing_can_be_turned_off():
    chunker = MailChunker.from_variant("attachments=off")
    chunks = _chunks(FIXTURES / "attachment.eml", chunker)
    assert all(chunk.metadata["mail"]["part"] == "body" for chunk in chunks)
    summary = chunks[0].metadata["mail"]["attachments"]
    assert {item["name"] for item in summary} == {"board-pack.pdf", "data.bin"}
    assert not any(item["indexed"] for item in summary)


def test_attachment_ids_are_unique_across_messages(tmp_path):
    first = _message("one", "body one", "<one@example.com>")
    first.add_attachment(
        b"same text", maintype="text", subtype="plain", filename="same.txt"
    )
    second = _message("two", "body two", "<two@example.com>")
    second.add_attachment(
        b"same text", maintype="text", subtype="plain", filename="same.txt"
    )
    path = _mbox_with(tmp_path / "box.mbox", [first, second])
    chunks = _chunks(path)
    attached = [
        chunk for chunk in chunks if chunk.metadata["mail"]["part"] == "attachment"
    ]
    assert len(attached) == 2
    assert len({chunk.chunk_id for chunk in attached}) == 2


def test_msg_is_read():
    chunks = _chunks(FIXTURES / "samples" / "outlook.msg")
    mail = chunks[0].metadata["mail"]
    assert mail["subject"] == "This is the subject"
    assert mail["from"] == "peterpan@neverland.com"
    assert mail["to"] == ["crocodile@neverland.com"]
    assert "This is a message" in " ".join(chunk.text for chunk in chunks)


def test_msg_without_python_oxmsg_raises(monkeypatch):
    monkeypatch.setitem(sys.modules, "oxmsg", None)
    with pytest.raises(MailSupportError, match="python-oxmsg"):
        MailChunker().handles(FIXTURES / "samples" / "outlook.msg")


def test_variant_reads_the_attachments_option():
    assert MailChunker.from_variant(None).attachments == "supported"
    assert MailChunker.from_variant("attachments=off").attachments == "off"
    assert MailChunker.from_variant("attachments=pdf+md").attachments == "pdf+md"


def test_walk_sets_the_source_and_document_path(tmp_path):
    (tmp_path / "plain.eml").write_bytes((FIXTURES / "plain.eml").read_bytes())
    chunker = MailChunker()
    chunks = list(chunker.chunk_folder(tmp_path))
    assert {local_path(chunk.locator) for chunk in chunks} == {"plain.eml"}
    assert chunks[0].metadata["document"]["path"] == "plain"
    assert all(chunk.chunk_id.startswith("plain.eml#") for chunk in chunks)


def test_mail_files_are_chunked_in_parallel(tmp_path, monkeypatch):
    for number in range(4):
        _mbox_with(
            tmp_path / f"box-{number}.mbox",
            [_message(f"subject {number}", "body " * 50, f"<{number}@example.com>")],
        )
    threads = set()
    original = MailChunker.chunk_file

    def recording(self, path):
        threads.add(threading.current_thread().name)
        time.sleep(0.01)
        yield from original(self, path)

    monkeypatch.setattr(MailChunker, "chunk_file", recording)
    serial_chunker = MailChunker()
    serial_chunker.begin_indexing()
    serial = [
        (chunk.chunk_id, chunk.text)
        for chunk in serial_chunker.chunk_folder(tmp_path, workers=1)
    ]
    serial_chunker.end_indexing()
    threads.clear()
    overlap_chunker = MailChunker()
    overlap_chunker.begin_indexing()
    overlap = [
        (chunk.chunk_id, chunk.text)
        for chunk in overlap_chunker.chunk_folder(tmp_path, workers=4)
    ]
    overlap_chunker.end_indexing()
    assert overlap == serial
    assert len(threads) > 1
