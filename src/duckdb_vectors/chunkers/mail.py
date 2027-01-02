"""Mailbox ingestion: one document per message from `.eml`, Maildir, mbox, `.msg`.

A mailbox is not a text file: an mbox or a Maildir holds many RFC 822 messages,
each with its own envelope, body renditions and attachments. This chunker walks
them, emits the envelope as filterable metadata, and delegates each attachment
to the format chunker that claims its MIME type.

`.msg` (Outlook) is read through `python-oxmsg`, a core dependency; everything
else uses the standard library (`email`, `mailbox`, `html.parser`). PST and OST
archives are not claimed: export them to mbox or `.eml` first.
"""

from __future__ import annotations

import datetime
import email
import email.policy
import hashlib
import logging
import mailbox
import mimetypes
import re
import tempfile
import threading
from collections.abc import Iterator
from email.message import EmailMessage, Message
from email.utils import format_datetime, getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel, Field

from duckdb_vectors.chunkers.filesystem import (
    DOCUMENT_KEY,
    FilesystemChunker,
    reserve,
)
from duckdb_vectors.chunkers.sidematter import SIDEMATTER_SUFFIX
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.extensions import ExtensionNotAvailableError
from duckdb_vectors.models import Chunk

logger = logging.getLogger(__name__)


class _MailRun(BaseModel):
    """The state of one ``chunk_file`` call, local so files can overlap."""

    source: str
    position: int = 0
    keys: set[str] = Field(default_factory=set)
    repeated: set[str] = Field(default_factory=set)


mimetypes.add_type("application/mbox", ".mbx")
mimetypes.add_type("application/vnd.ms-outlook", ".msg")

MAIL_KEY = "mail"
DEFAULT_ATTACHMENTS = "supported"
MAX_ATTACHMENTS = 100
MAX_MESSAGE_DEPTH = 3

_MAIL_SUFFIXES = frozenset({".eml", ".mbox", ".mbx"})
_MAILDIR_FOLDERS = frozenset({"cur", "new"})
_TEXT_TYPES = frozenset({"text/plain", "text/calendar"})
_HTML_TYPES = frozenset({"text/html"})
_SAFE_KEY = re.compile(r"[^A-Za-z0-9._@-]+")
_MBOX_FIRST_LINE = re.compile(rb"^From \S+ .+")
_SUPPORT_HINT = (
    "Outlook .msg files need python-oxmsg, a core dependency of duckdb-vectors; "
    "reinstall it with: pip install --force-reinstall duckdb-vectors"
)


class MailSupportError(RuntimeError):
    """A `.msg` file was found but python-oxmsg cannot be imported."""


def _oxmsg():
    """The `oxmsg` module, or an actionable `MailSupportError`."""
    try:
        import oxmsg
    except ImportError as exc:
        raise MailSupportError(_SUPPORT_HINT) from exc
    return oxmsg


def _parse_attachments(value: str) -> frozenset[str] | None:
    """What attachment content to index: `None` for all supported types."""
    tokens = {token.strip().lower() for token in value.split("+") if token.strip()}
    if not tokens or "supported" in tokens:
        return None
    if tokens == {"off"}:
        return frozenset()
    return frozenset(tokens)


class _Attachment(NamedTuple):
    """One MIME part kept aside from the body."""

    number: int
    name: str
    mime: str
    payload: bytes | None


class _HtmlText(HTMLParser):
    """Reduce an HTML body to readable text, keeping block boundaries."""

    _BLOCK = frozenset(
        {
            "address",
            "article",
            "blockquote",
            "br",
            "div",
            "dl",
            "fieldset",
            "figcaption",
            "figure",
            "footer",
            "form",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "header",
            "hr",
            "li",
            "main",
            "nav",
            "ol",
            "p",
            "pre",
            "section",
            "table",
            "td",
            "th",
            "tr",
            "ul",
        }
    )
    _SKIP = frozenset({"head", "script", "style", "title"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self._skip += 1
        elif tag == "li":
            self._parts.append("\n- ")
        elif tag in self._BLOCK:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "li":
            return
        elif tag in self._BLOCK:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._parts.append(data)

    @property
    def text(self) -> str:
        """The collected text, with runs of blank lines collapsed."""
        lines = [" ".join(line.split()) for line in "".join(self._parts).splitlines()]
        kept: list[str] = []
        for line in lines:
            if line:
                kept.append(line)
            elif kept and kept[-1] != "":
                kept.append("")
        return "\n".join(kept).strip()


def _html_to_text(html: str) -> str:
    """Convert an HTML body to text with the stdlib parser."""
    parser = _HtmlText()
    parser.feed(html)
    parser.close()
    return parser.text


def _header(message: Message, name: str) -> str:
    """One decoded header as text, or the empty string."""
    value = message.get(name)
    return str(value).strip() if value else ""


def _clean_id(value: str) -> str:
    """A message id without its angle brackets."""
    return value.strip().strip("<>").strip()


def _addresses(message: Message, name: str) -> list[str]:
    """The addresses of a recipient header, decoded."""
    values = [str(value) for value in message.get_all(name, [])]
    return [address for _, address in getaddresses(values) if address]


def _iso_date(value: str) -> str:
    """An RFC 822 or ISO date as ISO 8601, or the empty string."""
    if not value:
        return ""
    try:
        return parsedate_to_datetime(value).isoformat()
    except (TypeError, ValueError):
        pass
    try:
        return datetime.datetime.fromisoformat(value).isoformat()
    except ValueError:
        return ""


def _safe_key(value: str) -> str:
    """A message id reduced to a chunk-id-safe token."""
    safe = _SAFE_KEY.sub("-", value).strip("-")
    if len(safe) > 80:
        digest = hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:12]
        safe = f"{safe[:60]}-{digest}"
    return safe or "message"


def _payload_bytes(part: Message) -> bytes | None:
    """The decoded payload of a non-multipart part, when it is bytes."""
    payload = part.get_payload(decode=True)
    return payload if isinstance(payload, bytes) else None


def _subparts(part: Message) -> list[Message]:
    """The child parts of a multipart or message/rfc822 part."""
    payload = part.get_payload()
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, Message)]


def _part_text(part: Message) -> str:
    """A text part decoded with its charset, replacing undecodable bytes."""
    if isinstance(part, EmailMessage):
        try:
            text = part.get_content()
        except (LookupError, UnicodeDecodeError):
            text = None
        if isinstance(text, str):
            return text
    payload = _payload_bytes(part) or b""
    charset = part.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace")


class MailChunker(FilesystemChunker):
    """Index mailboxes and archives: one document per message.

    Claims `.eml` files (`message/rfc822`), mbox files (`application/mbox`, or
    a leading `From ` line), Maildir message files and `.msg` files. The
    `attachments` option is `off`, `supported` (default) or a `+`-separated
    list of MIME types or suffixes.
    """

    mimetypes = frozenset({"message/rfc822", "application/mbox"})
    options = frozenset({"attachments"})
    parallel_safe = True
    """Each file call keeps its state in a local run object; the attachment
    delegates are the format chunkers, which declare their own safety."""

    def __init__(self, attachments: str = DEFAULT_ATTACHMENTS) -> None:
        self.attachments = attachments
        self._wanted = _parse_attachments(attachments)
        self._maildir: dict[Path, bool] = {}
        self._members: list[FilesystemChunker] | None = None
        self.messages_skipped = 0
        self._damaged: dict[Path, set[str]] = {}
        self._counter_lock = threading.Lock()

    @classmethod
    def from_variant(cls, variant: str | None) -> MailChunker:
        """Build from `attachments=off|supported|pdf+md`; unknown keys ignored."""
        value = DEFAULT_ATTACHMENTS
        for item in (variant or "").split(","):
            key, separator, item_value = item.partition("=")
            if separator and key.strip() == "attachments":
                value = item_value.strip()
        return cls(attachments=value)

    def handles(self, path: Path) -> bool:
        """Claim a mail file by suffix, Maildir context or mbox first line."""
        if path.name.endswith(SIDEMATTER_SUFFIX):
            return False
        suffix = path.suffix.lower()
        if suffix == ".msg":
            _oxmsg()  # raises an actionable error when the extra is missing
            return True
        if suffix in _MAIL_SUFFIXES:
            return True
        if self._in_maildir(path):
            return True
        try:
            return not suffix and self._looks_like_mbox(path)
        except OSError:
            # Claimed, so that the walk reports it as unreadable: an archive
            # indexed before must not read as a deleted file.
            return True

    def _in_maildir(self, path: Path) -> bool:
        """Whether `path` is a message under a Maildir `cur/` or `new/`."""
        parent = path.parent
        if parent.name not in _MAILDIR_FOLDERS:
            return False
        if parent not in self._maildir:
            root = parent.parent
            self._maildir[parent] = (root / "cur").is_dir() and (root / "new").is_dir()
        return self._maildir[parent]

    def _looks_like_mbox(self, path: Path) -> bool:
        """Whether the file starts with an mbox `From ` separator line."""
        with path.open("rb") as handle:
            first = handle.readline(200)
        return bool(_MBOX_FIRST_LINE.match(first))

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """Yield the chunks of every message of `path`."""
        run = _MailRun(source=path.name)
        self._take_damaged(path)
        for number, message in enumerate(self._messages(path)):
            if message is None:
                self._skip_message(path, number, "")
                continue
            key = ""
            try:
                key = self._message_key(run, message, number)
                yield from self._message_chunks(run, message, key)
            except (MailSupportError, ExtensionNotAvailableError):
                raise
            except Exception:  # noqa: BLE001 - one bad message must not stop the walk
                # The key of a repeated id depends on the content, so it does
                # not tell which stored message this one was.
                known = key and key not in run.repeated
                self._skip_message(path, number, f"#{key}:" if known else "")

    def _skip_message(self, path: Path, number: int, part: str) -> None:
        """Count a damaged message; ``part`` starts its ids, or is empty."""
        with self._counter_lock:
            self.messages_skipped += 1
            self._damaged.setdefault(path, set()).add(part)
        logger.warning("%s: message %d could not be read and is skipped", path, number)

    def _take_damaged(self, path: Path) -> set[str]:
        """The id prefixes of the messages of ``path`` that were skipped."""
        with self._counter_lock:
            return self._damaged.pop(path, set())

    def _messages(self, path: Path) -> Iterator[Message | None]:
        """The messages of one mail file, parsed with the default policy.

        A message of an archive that cannot be extracted is ``None``, so that
        the messages after it keep their number.
        """
        if path.suffix.lower() == ".msg":
            yield self._from_msg(path)
            return
        if self._is_mbox(path):
            box = mailbox.mbox(str(path), create=False)
            try:
                for key in box.keys():
                    try:
                        raw = box.get_bytes(key)
                    except OSError:
                        raise  # the archive is away, not one bad message
                    except Exception:  # noqa: BLE001 - one bad message, keep the rest
                        yield None
                        continue
                    yield email.message_from_bytes(raw, policy=email.policy.default)
            finally:
                box.close()
            return
        yield email.message_from_bytes(path.read_bytes(), policy=email.policy.default)

    def _is_mbox(self, path: Path) -> bool:
        """Whether `path` is an mbox archive rather than one message."""
        if path.suffix.lower() in {".mbox", ".mbx"}:
            return True
        if mimetypes.guess_type(str(path))[0] == "application/mbox":
            return True
        return not path.suffix and self._looks_like_mbox(path)

    def _from_msg(self, path: Path) -> EmailMessage:
        """Normalize an Outlook `.msg` to an `EmailMessage`."""
        msg = _oxmsg().Message.load(str(path))
        headers = {
            str(name).lower(): str(value) for name, value in msg.message_headers.items()
        }
        message = EmailMessage()
        for name in (
            "from",
            "to",
            "cc",
            "date",
            "subject",
            "message-id",
            "in-reply-to",
            "references",
        ):
            value = headers.get(name)
            if value:
                message[name.title()] = value
        if not message.get("From") and msg.sender:
            message["From"] = msg.sender
        if not message.get("Subject") and msg.subject:
            message["Subject"] = msg.subject
        if not message.get("To") and msg.recipients:
            message["To"] = ", ".join(
                recipient.email_address or recipient.name
                for recipient in msg.recipients
                if recipient.email_address or recipient.name
            )
        if not message.get("Date") and msg.sent_date:
            sent = msg.sent_date
            message["Date"] = (
                format_datetime(sent) if sent.tzinfo else sent.strftime("%c")
            )
        body = msg.body or ""
        html = msg.html_body or ""
        if body:
            message.set_content(body)
        elif html:
            message.set_content(html, subtype="html")
        else:
            message.set_content("")
        for index, attachment in enumerate(msg.attachments):
            payload = attachment.file_bytes
            if not attachment.attached_by_value or payload is None:
                payload = b""
            maintype, _, subtype = (attachment.mime_type or "").partition("/")
            message.add_attachment(
                payload,
                maintype=maintype or "application",
                subtype=subtype or "octet-stream",
                filename=attachment.file_name or f"attachment-{index}",
            )
        return message

    def _message_key(self, run: _MailRun, message: Message, number: int) -> str:
        """A stable key for one message: its id, or a deterministic fallback."""
        message_id = _clean_id(_header(message, "Message-ID"))
        if message_id:
            key = _safe_key(message_id)
        else:
            basis = "|".join(
                (
                    _header(message, "Date"),
                    _header(message, "From"),
                    _header(message, "Subject"),
                    str(number),
                )
            )
            key = hashlib.sha256(basis.encode("utf-8", "replace")).hexdigest()[:16]
        if key in run.keys:
            digest = hashlib.sha256(message.as_bytes()).hexdigest()[:8]
            key = f"{key}-{digest}"
            run.repeated.add(key)
        run.keys.add(key)
        return key

    def _envelope(self, message: Message, key: str) -> dict:
        """The `mail` metadata every chunk of one message carries."""
        from_header = _header(message, "From")
        pairs = getaddresses([from_header]) if from_header else []
        sender, sender_name = (pairs[0][1], pairs[0][0]) if pairs else (from_header, "")
        return {
            "key": key,
            "from": sender,
            "from_name": sender_name,
            "to": _addresses(message, "To"),
            "cc": _addresses(message, "Cc"),
            "date": _iso_date(_header(message, "Date")),
            "subject": _header(message, "Subject"),
            "message_id": _clean_id(_header(message, "Message-ID")),
            "in_reply_to": _clean_id(_header(message, "In-Reply-To")),
            "references": [
                _clean_id(item) for item in _header(message, "References").split()
            ],
        }

    def _message_chunks(
        self, run: _MailRun, message: Message, key: str
    ) -> Iterator[Chunk]:
        """The body chunks, then the attachment chunks, of one message."""
        texts: list[str] = []
        htmls: list[str] = []
        attachments: list[_Attachment] = []
        self._collect(message, texts, htmls, attachments, depth=0)
        body = "\n\n".join(texts).strip()
        if not body:
            body = _html_to_text("\n\n".join(htmls))
        envelope = self._envelope(message, key)
        plans = [
            (attachment, self._member_for(attachment)) for attachment in attachments
        ]
        summary = [
            {
                "name": attachment.name,
                "mime": attachment.mime,
                "size": len(attachment.payload or b""),
                "indexed": member is not None,
            }
            for attachment, member in plans
        ]
        yield from self._body_chunks(run, body, envelope, summary)
        for attachment, member in plans:
            yield from self._attachment_chunks(run, attachment, envelope, member)

    def _collect(
        self,
        part: Message,
        texts: list[str],
        htmls: list[str],
        attachments: list[_Attachment],
        depth: int,
    ) -> None:
        """Sort one MIME part into body text or attachment, recursing."""
        content_type = part.get_content_type()
        if part.is_multipart() or content_type == "message/rfc822":
            if content_type == "message/rfc822":
                if depth >= MAX_MESSAGE_DEPTH:
                    nested = _subparts(part)
                    attachments.append(
                        self._attachment(
                            len(attachments),
                            "nested-message.eml",
                            "message/rfc822",
                            nested[0].as_bytes() if nested else None,
                        )
                    )
                    return
                for sub in _subparts(part):
                    self._collect(sub, texts, htmls, attachments, depth + 1)
                return
            for sub in _subparts(part):
                self._collect(sub, texts, htmls, attachments, depth)
            return
        filename = part.get_filename()
        disposition = part.get_content_disposition()
        if disposition != "attachment" and not filename:
            if content_type in _TEXT_TYPES:
                texts.append(_part_text(part))
                return
            if content_type in _HTML_TYPES:
                htmls.append(_part_text(part))
                return
        payload = _payload_bytes(part)
        name = (
            filename
            or f"part-{len(attachments)}{mimetypes.guess_extension(content_type) or ''}"
        )
        attachments.append(
            self._attachment(len(attachments), name, content_type, payload)
        )

    @staticmethod
    def _attachment(
        number: int, name: str, mime: str, payload: bytes | None
    ) -> _Attachment:
        return _Attachment(number=number, name=name, mime=mime, payload=payload)

    def _wants(self, attachment: _Attachment) -> bool:
        """Whether the user's `attachments` option lets this part be indexed."""
        if self._wanted is None:
            return True
        suffix = Path(attachment.name).suffix.lower().lstrip(".")
        return attachment.mime.lower() in self._wanted or (
            bool(suffix) and suffix in self._wanted
        )

    def _member_for(self, attachment: _Attachment) -> FilesystemChunker | None:
        """The registered chunker that claims this attachment, if any."""
        if (
            attachment.payload is None
            or not self._wants(attachment)
            or len(attachment.payload) > self.rules.max_file_bytes
        ):
            return None
        suffix = Path(attachment.name).suffix or (
            mimetypes.guess_extension(attachment.mime) or ".bin"
        )
        probe = Path(f"attachment{suffix}")
        for member in self._members_now():
            if member.handles(probe):
                return member
        return None

    def _members_now(self) -> list[FilesystemChunker]:
        """The delegable format chunkers, resolved once per run."""
        members = self._members
        if members is None:
            with self._counter_lock:
                members = self._members
                if members is None:
                    from duckdb_vectors.chunkers.registry import (
                        resolve_filesystem_chunkers,
                    )

                    members = [
                        chunker
                        for _, chunker in resolve_filesystem_chunkers(
                            exclude=frozenset({"mail", "composite"})
                        )
                    ]
                    self._members = members
        return members

    def _body_chunks(
        self, run: _MailRun, body: str, envelope: dict, summary: list[dict]
    ) -> Iterator[Chunk]:
        """The body split like text, with the envelope on every chunk."""
        subject = envelope["subject"]
        pieces = TextChunker().chunk(body, run.source) if body else []
        if not pieces:
            pieces = [
                Chunk(
                    chunk_id="",
                    text=subject or "(no content)",
                    locator=run.source,
                )
            ]
        for local, piece in enumerate(pieces):
            metadata: dict = {}
            reserve(metadata, DOCUMENT_KEY, {"title": subject or "(no subject)"})
            metadata[MAIL_KEY] = {
                **envelope,
                "part": "body",
                **({"attachments": summary} if summary else {}),
            }
            chunk = Chunk(
                chunk_id="",
                text=piece.text,
                locator=run.source,
                position=0,
                title=subject,
                metadata=metadata,
            )
            yield self._locate(run, chunk, f"{envelope['key']}:body:{local}")

    def _attachment_chunks(
        self,
        run: _MailRun,
        attachment: _Attachment,
        envelope: dict,
        member: FilesystemChunker | None,
    ) -> Iterator[Chunk]:
        """The chunks of one attachment, rebased onto its message."""
        details = {
            "index": attachment.number,
            "name": attachment.name,
            "mime": attachment.mime,
            "size": len(attachment.payload or b""),
            "indexed": member is not None,
        }
        if member is None or attachment.payload is None:
            return
        suffix = Path(attachment.name).suffix or (
            mimetypes.guess_extension(attachment.mime) or ".bin"
        )
        with tempfile.TemporaryDirectory(prefix="duckdb-vectors-mail-") as folder:
            temp = Path(folder) / f"attachment{suffix}"
            temp.write_bytes(attachment.payload)
            for local, sub in enumerate(member.chunk_file(temp)):
                metadata = {
                    key: value
                    for key, value in sub.metadata.items()
                    if key
                    not in {"document", "mail", "page", "section_path", "local_pos"}
                }
                part_details = dict(details)
                page = sub.metadata.get("page")
                section = sub.metadata.get("section_path")
                if page is not None:
                    part_details["page"] = page
                if section:
                    part_details["section_path"] = section
                title = (
                    f"{envelope['subject']} - {attachment.name}"
                    if envelope["subject"]
                    else attachment.name
                )
                reserve(metadata, DOCUMENT_KEY, {"title": title})
                metadata[MAIL_KEY] = {
                    **envelope,
                    "part": "attachment",
                    "attachment": part_details,
                }
                chunk = Chunk(
                    chunk_id="",
                    text=sub.text,
                    locator=run.source,
                    position=0,
                    title=title,
                    metadata=metadata,
                )
                yield self._locate(
                    run,
                    chunk,
                    f"{envelope['key']}:attachment:{attachment.number}:{local}",
                )

    def _locate(self, run: _MailRun, chunk: Chunk, suffix: str) -> Chunk:
        """Assign the monotonic position and the provisional id with its suffix."""
        chunk.position = run.position
        run.position += 1
        chunk.chunk_id = f"{run.source}#{suffix}"
        return chunk

    def _chunk_id(self, source: str, chunk: Chunk) -> str:
        """Namespace the id under the message container: `{source}#{suffix}`.

        The suffix was written into the provisional id by :meth:`_locate`, so
        this is stateless and safe when several files overlap.
        """
        _, separator, suffix = chunk.chunk_id.partition("#")
        if not separator:  # pragma: no cover - only on a direct chunk_file call
            return chunk.chunk_id
        return f"{source}#{suffix}"

    def begin_indexing(self) -> None:
        """Resolve the delegable chunkers and start their run-scoped resources."""
        for member in self._members_now():
            member.configure(self.rules)
            member.begin_indexing()

    def end_indexing(self) -> None:
        """Release every member's run-scoped resources, best effort."""
        first_error: Exception | None = None
        for member in self._members or []:
            try:
                member.end_indexing()
            except Exception as exc:  # noqa: BLE001 - best-effort teardown
                if first_error is None:
                    first_error = exc
        if first_error is not None:
            raise first_error
