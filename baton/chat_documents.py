"""Documents attached to a chat message: text, code and PDF (CH-08).

A document is read on this computer and nothing leaves it. What a file is gets
decided by its content, never by its name: a PDF starts with `%PDF-`, and
anything else must decode as text. Everything is bounded (size, pages,
characters), and a file named like an `.env` is refused, because what goes
into a message is saved with the conversation.

For a local model the text is put inside the message. For an agent it is saved
next to the images of that chat and the agent is given the path.
"""

from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .sandbox import CONTAINER_UPLOADS

MAX_DOCS = 5                         # per message
MAX_FILE_BYTES = 8 * 1024 * 1024     # a PDF as uploaded
MAX_TEXT_BYTES = 1024 * 1024         # a text or code file as uploaded
MAX_PDF_PAGES = 300
MAX_DOC_CHARS = 150_000              # text kept from one document, about 37,000 tokens
CHARS_PER_TOKEN = 4                  # a rough guide shown to the owner, never used as a limit

_ENV_NAME = re.compile(r"(^|[\\/])\.env(\.|$)", re.IGNORECASE)
_SAFE = re.compile(r"[^\w. -]+")      # letters of any alphabet, digits, _ . space -
BEGIN = "--- Attached document: {name} ---"
END = "--- End of document ---"


class DocumentError(ValueError):
    """A file that cannot be attached. `key` names the reason (a `doc_err_*` string);
    `detail` fills its placeholder when it has one."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(key)
        self.key, self.detail = key, detail


@dataclass(frozen=True)
class Document:
    name: str            # safe to show and to use as a file name
    kind: str            # "pdf" or "text"
    text: str
    size: int            # bytes of the uploaded file
    pages: int = 0       # PDF pages read
    truncated: bool = False

    @property
    def tokens(self) -> int:
        return max(1, len(self.text) // CHARS_PER_TOKEN)

    def info(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "text": self.text, "size": self.size, "pages": self.pages,
                "chars": len(self.text), "tokens": self.tokens, "truncated": self.truncated}

    def block(self) -> str:
        """The document as it goes inside a local model's message."""
        return f"{BEGIN.format(name=self.name)}\n{self.text}\n{END}"


def is_env_name(name: Any) -> bool:
    """`.env`, `.env.local`, `folder/.env` ... What they hold would be saved with the chat."""
    return bool(_ENV_NAME.search(str(name or "").strip()))


def safe_name(name: Any) -> str:
    """The last part of the name, with nothing that could act as a path."""
    base = re.split(r"[\\/]", str(name or ""))[-1].strip()
    base = _SAFE.sub("_", base).strip(" .")[:80]
    return base or "document"


def _clean(text: str) -> tuple[str, bool]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    # A line that looks like our own delimiter must not end the document early.
    text = text.replace(END, END.replace("-", "~"))
    text = re.sub(r"\n{4,}", "\n\n\n", text).strip()
    if len(text) > MAX_DOC_CHARS:
        return text[:MAX_DOC_CHARS].rstrip() + "\n[… document cut here]", True
    return text, False


def _decode_text(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise DocumentError("not_text") from exc
    # Text with control characters is a binary file that happened to decode.
    odd = sum(1 for ch in text[:20_000] if ord(ch) < 32 and ch not in "\n\r\t\f")
    if odd > max(2, len(text[:20_000]) // 200):
        raise DocumentError("not_text")
    return text


def _pdf_text(raw: bytes) -> tuple[str, int]:
    # Imported here: only a PDF needs the library.
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise DocumentError("pdf_password")
        parts: list[str] = []
        total = pages = 0
        for page in reader.pages:
            if pages >= MAX_PDF_PAGES or total > MAX_DOC_CHARS:
                break
            text = (page.extract_text() or "").strip()
            pages += 1
            if text:
                parts.append(text)
                total += len(text)
    except DocumentError:
        raise
    except (PyPdfError, ValueError, KeyError, IndexError, TypeError, RecursionError, OSError) as exc:
        raise DocumentError("pdf_unreadable", type(exc).__name__) from exc
    if not parts:
        raise DocumentError("pdf_no_text")
    return "\n\n".join(parts), pages


def read_document(name: Any, data: Any) -> Document:
    """A document from its name and its base64 content, or DocumentError."""
    shown = safe_name(name)
    if is_env_name(name):
        raise DocumentError("env")
    if not isinstance(data, str):
        raise DocumentError("broken")
    if "," in data[:100] and data.lstrip().startswith("data:"):
        data = data.split(",", 1)[1]                 # a data: URL from the browser's file reader
    packed = "".join(data.split())
    if len(packed) > MAX_FILE_BYTES * 4 // 3 + 16:
        raise DocumentError("too_large", str(MAX_FILE_BYTES // (1024 * 1024)))
    try:
        raw = base64.b64decode(packed, validate=True)
    except ValueError as exc:
        raise DocumentError("broken") from exc
    if not raw:
        raise DocumentError("empty")
    if raw.lstrip()[:5] == b"%PDF-":
        text, pages = _pdf_text(raw)
        kind = "pdf"
    else:
        if len(raw) > MAX_TEXT_BYTES:
            raise DocumentError("text_too_large", str(MAX_TEXT_BYTES // 1024))
        text, pages, kind = _decode_text(raw), 0, "text"
    text, truncated = _clean(text)
    if not text:
        raise DocumentError("empty")
    return Document(name=shown, kind=kind, text=text, size=len(raw), pages=pages, truncated=truncated)


def from_page(items: Any) -> list[Document]:
    """Documents the page sends with a message: `[{name, text}]`, read earlier by
    `read_document`. They are checked again, because the page is not trusted."""
    if items in (None, []):
        return []
    if not isinstance(items, list) or len(items) > MAX_DOCS:
        raise DocumentError("too_many", str(MAX_DOCS))
    out: list[Document] = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            raise DocumentError("broken")
        if is_env_name(item.get("name")):
            raise DocumentError("env")
        name = safe_name(item.get("name"))
        text, truncated = _clean(item["text"])
        if not text:
            raise DocumentError("empty")
        out.append(Document(name=name, kind="pdf" if item.get("kind") == "pdf" else "text", text=text,
                            size=len(text.encode("utf-8")), truncated=truncated))
    return out


def save_for_agent(upload_dir: Path, documents: list[Document]) -> list[Path]:
    """Write each document's text where the chat's images go, and return the paths."""
    if not documents:
        return []
    upload_dir.mkdir(parents=True, exist_ok=True)
    start = len(list(upload_dir.iterdir()))
    saved: list[Path] = []
    for number, doc in enumerate(documents, start=start + 1):
        # A PDF is saved as the text read from it, so every agent can open it.
        name = doc.name + ".txt" if doc.kind == "pdf" else doc.name
        target = upload_dir / f"doc_{number:02d}_{name}"
        target.write_text(doc.text, encoding="utf-8")
        saved.append(target)
    return saved


def seen_path(chat: Any, path: Path) -> str:
    """HX-86: where the agent of `chat` finds a file he attached: in its container it is another path."""
    return f"{CONTAINER_UPLOADS}/{path.parent.name}/{path.name}" if path.parent.name in getattr(chat, "uploads_seen", ()) else str(path)


def own_upload(chat: Any, path: Any) -> bool:
    """True when `path`, as the agent of `chat` says it, is a file he attached to this conversation."""
    mine, seen = getattr(chat, "upload_dir", None), getattr(chat, "uploads_seen", ())
    if not seen or mine is None:
        return is_own_upload(mine, path)
    parts = path.split("/") if isinstance(path, str) else []
    if len(parts) != 4 or f"/{parts[1]}" != CONTAINER_UPLOADS or parts[0] or parts[2] not in seen or parts[3] in ("", ".", ".."):
        return False
    folder = Path(mine).parent / parts[2]
    return is_own_upload(folder, str(folder / parts[3]))


def is_own_upload(upload_dir: Path | None, path: Any) -> bool:
    """True when `path` is a file inside this chat's own upload folder: something the
    owner attached to this very conversation. Reading it back needs no second question.
    A link that leads elsewhere does not count."""
    if upload_dir is None or not isinstance(path, str) or not path.strip():
        return False
    try:
        target = Path(path).expanduser().resolve()
        return target.is_file() and target.is_relative_to(Path(upload_dir).resolve())
    except (OSError, ValueError):
        return False
