"""File storage (local filesystem by default, optional S3-compatible) and text extraction."""
from __future__ import annotations

import hashlib
import io
import mimetypes
import re
import uuid
from pathlib import Path

from app.core.config import get_settings

settings = get_settings()
ALLOWED_EXT = {".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".md", ".csv", ".json", ".png", ".jpg", ".jpeg",
               ".dwg", ".dxf", ".ifc", ".rvt", ".zip", ".py"}


class StorageError(RuntimeError):
    pass


def safe_filename(name: str) -> str:
    name = Path(name).name
    name = re.sub(r"[^\w.\- ؀-ۿ]", "_", name).strip() or "file"
    return name[:180]


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root)):
            raise StorageError("invalid storage key")
        return p

    def put(self, key: str, data: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        p = self._path(key)
        if p.exists():
            p.unlink()


class S3Storage:  # pragma: no cover - requires external service
    def __init__(self):
        import boto3  # optional dependency

        self.bucket = settings.s3_bucket
        self.client = boto3.client("s3", endpoint_url=settings.s3_endpoint_url,
                                   aws_access_key_id=settings.s3_access_key,
                                   aws_secret_access_key=settings.s3_secret_key)

    def put(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


_storage = None


def storage():
    global _storage
    if _storage is None:
        _storage = S3Storage() if settings.storage_backend == "s3" else LocalStorage(settings.storage_dir)
    return _storage


def store_bytes(data: bytes, filename: str, prefix: str = "docs") -> tuple[str, str, str, int]:
    """Returns (storage_key, sha256, mime, size)."""
    filename = safe_filename(filename)
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise StorageError(f"File type {ext or '(none)'} is not allowed")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise StorageError("File too large")
    sha = hashlib.sha256(data).hexdigest()
    key = f"{prefix}/{uuid.uuid4().hex[:12]}/{filename}"
    storage().put(key, data)
    mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return key, sha, mime, len(data)


def extract_text(data: bytes, filename: str) -> str:
    """Best-effort text extraction for knowledge ingestion and agent reading."""
    ext = Path(filename).suffix.lower()
    try:
        if ext in (".txt", ".md", ".csv", ".json"):
            return data.decode("utf-8", errors="replace")
        if ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            return "\n\n".join(f"[page {i + 1}]\n{p.extract_text() or ''}" for i, p in enumerate(reader.pages))
        if ext == ".docx":
            import docx

            d = docx.Document(io.BytesIO(data))
            parts = [p.text for p in d.paragraphs]
            for t in d.tables:
                for row in t.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            return "\n".join(parts)
        if ext == ".xlsx":
            import openpyxl

            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
            out = []
            for ws in wb.worksheets:
                out.append(f"[sheet {ws.title}]")
                for row in ws.iter_rows(values_only=True):
                    if any(v is not None for v in row):
                        out.append(" | ".join("" if v is None else str(v) for v in row))
            return "\n".join(out)
        if ext == ".pptx":
            from pptx import Presentation

            prs = Presentation(io.BytesIO(data))
            out = []
            for i, slide in enumerate(prs.slides, 1):
                out.append(f"[slide {i}]")
                for shp in slide.shapes:
                    if shp.has_text_frame:
                        out.append(shp.text_frame.text)
            return "\n".join(out)
    except Exception as exc:  # noqa: BLE001
        return f"[text extraction failed: {exc}]"
    return f"[binary file {filename}: no text extraction available — requires a compatible CAD/BIM integration]"
