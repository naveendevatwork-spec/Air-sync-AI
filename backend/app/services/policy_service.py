"""Airline PDF Policy Knowledge Base ingestion, structure-aware chunking, and versioning."""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pymupdf
from app.agent.embeddings import EmbeddingProviderError, embedding_client
from app.core.config import get_settings
from app.models.entities import (
    Airline,
    AirlinePolicyChunk,
    AirlinePolicyDocument,
    AuditLog,
    PolicyProcessingJob,
    User,
)
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

logger = logging.getLogger(__name__)

VALID_POLICY_CATEGORIES = {
    "DELAY",
    "CANCELLATION",
    "REFUND",
    "REBOOKING",
    "VOUCHER_BENEFITS",
    "BAGGAGE",
    "SPECIAL_ASSISTANCE",
    "GENERAL",
    "REGULATORY_DGCA",
}

_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:Section|Article|Clause|Chapter|Part)\s+\d+[^\n]{0,100}"
    r"|\d+(?:\.\d+){0,3}\s+[A-Z][^\n]{2,100}"
    r"|#{1,4}\s+[^\n]{2,100}"
    r"|[A-Z][A-Z0-9\s,&/\-]{4,80}"
    r")$"
)


@dataclass
class ExtractedPage:
    page_number: int
    text: str


@dataclass
class PolicyChunkCandidate:
    chunk_index: int
    page_number: int
    page_range: str
    section_heading: str
    chunk_text: str
    token_estimate: int


def _sanitize_filename(name: str) -> str:
    base = Path(name).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned or 'policy'}.pdf"
    return cleaned[:120]


def validate_pdf_upload(filename: str, content_type: str | None, data: bytes) -> None:
    s = get_settings()
    if not filename or not filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF files (.pdf) are supported for policy upload.")
    if content_type and "pdf" not in content_type.lower() and content_type != "application/octet-stream":
        raise ValueError(f"Invalid content type '{content_type}'. Expected application/pdf.")
    if not data or len(data) < 32:
        raise ValueError("Uploaded PDF file is empty.")
    max_bytes = int(s.POLICY_MAX_FILE_MB) * 1024 * 1024
    if len(data) > max_bytes:
        raise ValueError(f"PDF exceeds maximum allowed size of {s.POLICY_MAX_FILE_MB} MB.")
    if not data.lstrip().startswith(b"%PDF-"):
        raise ValueError("Uploaded file is not a valid readable PDF document.")


def store_original_pdf(
    *,
    scope: str,
    airline_code: str,
    version: int,
    filename: str,
    data: bytes,
) -> tuple[str, str]:
    """Store PDF in Supabase Storage if configured, else local project storage directory."""
    s = get_settings()
    safe_name = _sanitize_filename(filename)
    folder = "regulatory" if scope == "REGULATORY" else airline_code.upper()
    rel_path = f"{folder}/v{version}_{uuid.uuid4().hex[:8]}_{safe_name}"

    if s.SUPABASE_URL.strip() and s.SUPABASE_SERVICE_ROLE_KEY.strip():
        bucket = s.SUPABASE_POLICY_BUCKET.strip() or "airline-policies"
        upload_url = f"{s.SUPABASE_URL.rstrip('/')}/storage/v1/object/{bucket}/{rel_path}"
        headers = {
            "Authorization": f"Bearer {s.SUPABASE_SERVICE_ROLE_KEY.strip()}",
            "apikey": s.SUPABASE_SERVICE_ROLE_KEY.strip(),
            "Content-Type": "application/pdf",
            "x-upsert": "true",
        }
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(upload_url, headers=headers, content=data)
            if resp.status_code in {200, 201}:
                return "supabase_storage", f"{bucket}/{rel_path}"
            logger.warning("Supabase Storage upload returned HTTP %s; falling back to local project storage.", resp.status_code)
        except Exception as exc:
            logger.warning("Supabase Storage upload error (%s); falling back to local project storage.", type(exc).__name__)

    root = Path(s.POLICY_STORAGE_DIR)
    dest = root / rel_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return "local_storage", dest.as_posix()


def read_stored_pdf_bytes(doc: AirlinePolicyDocument) -> bytes:
    s = get_settings()
    if doc.storage_provider == "supabase_storage" and s.SUPABASE_URL and s.SUPABASE_SERVICE_ROLE_KEY:
        url = f"{s.SUPABASE_URL.rstrip('/')}/storage/v1/object/{doc.storage_path}"
        headers = {
            "Authorization": f"Bearer {s.SUPABASE_SERVICE_ROLE_KEY.strip()}",
            "apikey": s.SUPABASE_SERVICE_ROLE_KEY.strip(),
        }
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.content
        raise FileNotFoundError("Original PDF could not be retrieved from Supabase Storage.")

    p = Path(doc.storage_path)
    if not p.exists():
        raise FileNotFoundError("Original policy PDF file is missing on disk.")
    return p.read_bytes()


def extract_pdf_pages(data: bytes) -> list[ExtractedPage]:
    """Extract clean normalized text and Markdown-formatted tables per page using PyMuPDF."""
    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"PyMuPDF could not open PDF document: {exc}") from exc

    pages: list[ExtractedPage] = []
    try:
        if pdf.is_encrypted:
            raise ValueError("Encrypted/password-protected PDFs are not supported.")
        for idx, page in enumerate(pdf, start=1):
            text_parts: list[str] = []
            raw_text = (page.get_text("text") or "").replace("\r\n", "\n")
            raw_text = re.sub(r"[ \t]+", " ", raw_text)
            raw_text = re.sub(r"\n{3,}", "\n\n", raw_text).strip()
            if raw_text:
                text_parts.append(raw_text)

            # Extract structured tables if present to preserve eligibility rows cleanly
            try:
                finder = page.find_tables()
                for tbl in getattr(finder, "tables", []):
                    rows = tbl.extract() or []
                    cleaned_rows = [
                        " | ".join((cell or "").replace("\n", " ").strip() for cell in row)
                        for row in rows
                        if any((cell or "").strip() for cell in row)
                    ]
                    if len(cleaned_rows) >= 2:
                        header_sep = " | ".join("---" for _ in rows[0])
                        md_table = "\n".join(
                            [cleaned_rows[0], header_sep, *cleaned_rows[1:]]
                        )
                        if md_table not in raw_text:
                            text_parts.append(f"[POLICY TABLE]\n{md_table}\n[/POLICY TABLE]")
            except Exception as tbl_exc:
                logger.debug("Table extraction skipped on page %d (%s)", idx, tbl_exc)

            combined = "\n\n".join(text_parts).strip()
            if combined:
                pages.append(ExtractedPage(page_number=idx, text=combined))
    finally:
        pdf.close()

    if not pages:
        raise ValueError(
            "No extractable text found in PDF. If this is a scanned image-only PDF, please upload a text-selectable PDF."
        )
    return pages


def _split_atomic_blocks(page_text: str) -> list[tuple[bool, str]]:
    """Split page text into (is_heading, block_text), keeping tables/lists together."""
    lines = page_text.split("\n")
    blocks: list[tuple[bool, str]] = []
    buf: list[str] = []
    in_table = False

    def flush_buf() -> None:
        nonlocal buf
        joined = "\n".join(buf).strip()
        if joined:
            blocks.append((False, joined))
        buf = []

    for line in lines:
        s = line.strip()
        if s == "[POLICY TABLE]":
            flush_buf()
            in_table = True
            buf.append(s)
            continue
        if s == "[/POLICY TABLE]":
            buf.append(s)
            in_table = False
            flush_buf()
            continue
        if in_table:
            buf.append(s)
            continue

        if not s:
            flush_buf()
            continue

        is_pipe_table = s.count("|") >= 2
        if not is_pipe_table and len(s) <= 100 and _HEADING_RE.match(s):
            flush_buf()
            blocks.append((True, s.lstrip("#").strip()))
            continue

        buf.append(s)

    flush_buf()
    return blocks


def chunk_policy_pages(
    pages: list[ExtractedPage],
    *,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[PolicyChunkCandidate]:
    """Structure-aware chunker preserving headings, tables, and page references."""
    s = get_settings()
    max_chars = max(350, int(chunk_size or s.POLICY_CHUNK_SIZE))
    overlap = max(0, min(max_chars // 2, int(chunk_overlap or s.POLICY_CHUNK_OVERLAP)))

    chunks: list[PolicyChunkCandidate] = []
    current_heading = "General Policy"
    cur_parts: list[str] = []
    cur_pages: list[int] = []

    def emit_chunk() -> None:
        nonlocal cur_parts, cur_pages
        body = "\n\n".join(cur_parts).strip()
        if not body:
            return
        min_p = min(cur_pages)
        max_p = max(cur_pages)
        page_range = str(min_p) if min_p == max_p else f"{min_p}-{max_p}"
        prefixed = (
            body
            if body.startswith(f"[{current_heading}]")
            else f"[{current_heading}]\n{body}"
        )
        chunks.append(
            PolicyChunkCandidate(
                chunk_index=len(chunks),
                page_number=min_p,
                page_range=page_range,
                section_heading=current_heading[:250],
                chunk_text=prefixed,
                token_estimate=max(1, len(prefixed) // 4),
            )
        )
        if overlap > 0 and len(body) > overlap:
            tail = body[-overlap:]
            cur_parts = [f"(continued) {tail}"]
            cur_pages = [max_p]
        else:
            cur_parts = []
            cur_pages = []

    for page in pages:
        for is_heading, block in _split_atomic_blocks(page.text):
            if is_heading:
                if sum(len(p) for p in cur_parts) > 220:
                    emit_chunk()
                    cur_parts = []
                    cur_pages = []
                current_heading = block
                continue

            cur_len = sum(len(p) for p in cur_parts)
            is_table_block = "[POLICY TABLE]" in block or block.count("|") >= 4
            limit = int(max_chars * 1.45) if is_table_block else max_chars

            if cur_parts and cur_len + len(block) + 2 > limit:
                emit_chunk()

            # Split huge single prose paragraphs gracefully on sentence boundaries
            if len(block) > max_chars * 1.5 and not is_table_block:
                sentences = re.split(r"(?<=[.!?])\s+", block)
                sub = ""
                for sent in sentences:
                    if sub and len(sub) + len(sent) + 1 > max_chars:
                        cur_parts.append(sub.strip())
                        cur_pages.append(page.page_number)
                        emit_chunk()
                        sub = sent
                    else:
                        sub = f"{sub} {sent}".strip()
                if sub:
                    cur_parts.append(sub.strip())
                    cur_pages.append(page.page_number)
            else:
                cur_parts.append(block)
                cur_pages.append(page.page_number)

    if cur_parts:
        # Flush remaining parts without leaving trailing overlap duplicate
        body = "\n\n".join(cur_parts).strip()
        if body and not body.startswith("(continued)") or (len(cur_parts) > 1 or not chunks):
            min_p = min(cur_pages)
            max_p = max(cur_pages)
            page_range = str(min_p) if min_p == max_p else f"{min_p}-{max_p}"
            prefixed = (
                body
                if body.startswith(f"[{current_heading}]")
                else f"[{current_heading}]\n{body}"
            )
            chunks.append(
                PolicyChunkCandidate(
                    chunk_index=len(chunks),
                    page_number=min_p,
                    page_range=page_range,
                    section_heading=current_heading[:250],
                    chunk_text=prefixed,
                    token_estimate=max(1, len(prefixed) // 4),
                )
            )

    return chunks


def serialize_job(job: PolicyProcessingJob | None) -> dict[str, Any] | None:
    if not job:
        return None
    return {
        "id": job.id,
        "extraction_status": job.extraction_status,
        "chunking_status": job.chunking_status,
        "embedding_status": job.embedding_status,
        "indexing_status": job.indexing_status,
        "total_chunks": job.total_chunks,
        "embedded_chunks": job.embedded_chunks,
        "retry_count": job.retry_count,
        "error_message": job.error_message,
        "started_at": job.started_at.isoformat(),
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


def serialize_policy_document(doc: AirlinePolicyDocument) -> dict[str, Any]:
    latest_job = sorted(doc.jobs, key=lambda j: j.started_at, reverse=True)[0] if doc.jobs else None
    return {
        "id": doc.id,
        "airline_id": doc.airline_id,
        "airline_code": doc.airline_code,
        "scope": doc.scope,
        "document_name": doc.document_name,
        "policy_category": doc.policy_category,
        "version": doc.version,
        "effective_date": doc.effective_date,
        "storage_provider": doc.storage_provider,
        "storage_path": doc.storage_path,
        "file_size_bytes": doc.file_size_bytes,
        "page_count": doc.page_count,
        "uploaded_by_user_id": doc.uploaded_by_user_id,
        "uploaded_at": doc.uploaded_at.isoformat(),
        "processing_status": doc.processing_status,
        "lifecycle_status": doc.lifecycle_status,
        "is_active": doc.is_active,
        "chunk_count": doc.chunk_count,
        "embedding_model": doc.embedding_model,
        "error_message": doc.error_message,
        "latest_job": serialize_job(latest_job),
    }


def get_authorized_policy_doc(
    db: Session, *, doc_id: str, staff_user: User, allow_regulatory_read: bool = False
) -> AirlinePolicyDocument:
    doc = (
        db.query(AirlinePolicyDocument)
        .options(joinedload(AirlinePolicyDocument.jobs))
        .filter(AirlinePolicyDocument.id == doc_id)
        .first()
    )
    if not doc:
        raise ValueError(f"Policy document '{doc_id}' not found.")
    if doc.scope == "REGULATORY":
        if not allow_regulatory_read and doc.uploaded_by_user_id != staff_user.id:
            pass
        return doc
    if doc.airline_id != staff_user.airline_id:
        raise PermissionError("Access denied: policy document belongs to another airline.")
    return doc


def list_policy_documents_for_staff(
    db: Session, *, staff_user: User, include_regulatory: bool = True
) -> list[dict[str, Any]]:
    q = db.query(AirlinePolicyDocument).options(joinedload(AirlinePolicyDocument.jobs))
    if include_regulatory:
        q = q.filter(
            (AirlinePolicyDocument.airline_id == staff_user.airline_id)
            | (AirlinePolicyDocument.scope == "REGULATORY")
        )
    else:
        q = q.filter(
            AirlinePolicyDocument.airline_id == staff_user.airline_id,
            AirlinePolicyDocument.scope == "AIRLINE",
        )
    docs = q.order_by(
        AirlinePolicyDocument.scope.asc(),
        AirlinePolicyDocument.document_name.asc(),
        AirlinePolicyDocument.version.desc(),
    ).all()
    return [serialize_policy_document(d) for d in docs]


def ingest_policy_pdf(
    db: Session,
    *,
    staff_user: User,
    airline: Airline,
    filename: str,
    content_type: str | None,
    file_bytes: bytes,
    policy_category: str,
    document_name: str | None = None,
    effective_date: str | None = None,
    scope: str = "AIRLINE",
    activate_on_success: bool = True,
) -> dict[str, Any]:
    """Process an uploaded PDF into versioned pgvector chunks without risking active policies."""
    validate_pdf_upload(filename, content_type, file_bytes)

    norm_scope = "REGULATORY" if scope.upper() == "REGULATORY" else "AIRLINE"
    norm_cat = policy_category.upper().strip()
    if norm_cat not in VALID_POLICY_CATEGORIES:
        norm_cat = "GENERAL"
    if norm_scope == "REGULATORY":
        norm_cat = "REGULATORY_DGCA"

    doc_title = (document_name or Path(filename).stem).strip()[:200]
    target_airline_id = None if norm_scope == "REGULATORY" else airline.id
    target_airline_code = "DGCA" if norm_scope == "REGULATORY" else airline.code

    max_ver = (
        db.query(func.max(AirlinePolicyDocument.version))
        .filter(
            AirlinePolicyDocument.airline_id == target_airline_id,
            AirlinePolicyDocument.scope == norm_scope,
            AirlinePolicyDocument.policy_category == norm_cat,
            AirlinePolicyDocument.document_name == doc_title,
        )
        .scalar()
        or 0
    )
    next_version = int(max_ver) + 1
    sha256 = hashlib.sha256(file_bytes).hexdigest()

    storage_provider, storage_path = store_original_pdf(
        scope=norm_scope,
        airline_code=target_airline_code,
        version=next_version,
        filename=filename,
        data=file_bytes,
    )

    emb_cfg = embedding_client.get_config()
    doc = AirlinePolicyDocument(
        airline_id=target_airline_id,
        airline_code=target_airline_code,
        scope=norm_scope,
        document_name=doc_title,
        policy_category=norm_cat,
        version=next_version,
        effective_date=(effective_date or "").strip() or None,
        storage_provider=storage_provider,
        storage_path=storage_path,
        file_sha256=sha256,
        file_size_bytes=len(file_bytes),
        page_count=0,
        uploaded_by_user_id=staff_user.id,
        processing_status="PROCESSING",
        lifecycle_status="DRAFT",
        is_active=False,
        chunk_count=0,
        embedding_model=emb_cfg.model,
    )
    db.add(doc)
    db.flush()

    job = PolicyProcessingJob(
        document_id=doc.id,
        airline_id=target_airline_id,
        extraction_status="PROCESSING",
        chunking_status="PENDING",
        embedding_status="PENDING",
        indexing_status="PENDING",
    )
    db.add(job)
    db.flush()

    try:
        pages = extract_pdf_pages(file_bytes)
        doc.page_count = len(pages)
        job.extraction_status = "COMPLETED"
        job.chunking_status = "PROCESSING"

        candidates = chunk_policy_pages(pages)
        if not candidates:
            raise ValueError("Document yielded zero indexable text chunks.")
        job.total_chunks = len(candidates)
        job.chunking_status = "COMPLETED"
        job.embedding_status = "PROCESSING"

        vectors = embedding_client.embed_texts(
            [c.chunk_text for c in candidates],
            input_type="passage",
        )
        job.embedded_chunks = len(vectors)
        job.embedding_status = "COMPLETED"
        job.indexing_status = "PROCESSING"

        if activate_on_success:
            prev_docs = (
                db.query(AirlinePolicyDocument)
                .filter(
                    AirlinePolicyDocument.airline_id == target_airline_id,
                    AirlinePolicyDocument.scope == norm_scope,
                    AirlinePolicyDocument.policy_category == norm_cat,
                    AirlinePolicyDocument.document_name == doc_title,
                    AirlinePolicyDocument.id != doc.id,
                    AirlinePolicyDocument.is_active.is_(True),
                )
                .all()
            )
            for prev in prev_docs:
                prev.is_active = False
                prev.lifecycle_status = "ARCHIVED"
                db.query(AirlinePolicyChunk).filter(
                    AirlinePolicyChunk.document_id == prev.id
                ).update({"is_active": False})

        chunk_rows = [
            AirlinePolicyChunk(
                document_id=doc.id,
                airline_id=target_airline_id,
                airline_code=target_airline_code,
                scope=norm_scope,
                policy_version=next_version,
                policy_category=norm_cat,
                effective_date=doc.effective_date,
                source_document_name=doc_title,
                section_heading=c.section_heading,
                page_number=c.page_number,
                page_range=c.page_range,
                chunk_index=c.chunk_index,
                chunk_text=c.chunk_text,
                token_estimate=c.token_estimate,
                embedding=vec,
                embedding_model=emb_cfg.model,
                is_active=bool(activate_on_success),
            )
            for c, vec in zip(candidates, vectors, strict=True)
        ]
        db.add_all(chunk_rows)

        doc.chunk_count = len(chunk_rows)
        doc.processing_status = "COMPLETED"
        doc.lifecycle_status = "ACTIVE" if activate_on_success else "DRAFT"
        doc.is_active = bool(activate_on_success)

        job.indexing_status = "COMPLETED"
        job.completed_at = datetime.now(timezone.utc)

        db.add(
            AuditLog(
                actor_id=staff_user.id,
                actor_role=staff_user.role,
                airline_id=airline.id,
                action="POLICY_DOCUMENT_INDEXED",
                resource_type="policy_document",
                resource_id=doc.id,
                details=(
                    f"doc={doc_title}, scope={norm_scope}, cat={norm_cat}, v={next_version}, "
                    f"chunks={len(chunk_rows)}, active={doc.is_active}"
                ),
            )
        )
        db.commit()
    except (ValueError, EmbeddingProviderError, Exception) as exc:
        err_msg = str(exc)
        job.completed_at = datetime.now(timezone.utc)
        job.error_message = err_msg
        if job.extraction_status != "COMPLETED":
            job.extraction_status = "FAILED"
        elif job.chunking_status != "COMPLETED":
            job.chunking_status = "FAILED"
        elif job.embedding_status != "COMPLETED":
            job.embedding_status = "FAILED"
        else:
            job.indexing_status = "FAILED"

        doc.processing_status = "FAILED"
        doc.lifecycle_status = "FAILED"
        doc.is_active = False
        doc.error_message = err_msg

        db.add(
            AuditLog(
                actor_id=staff_user.id,
                actor_role=staff_user.role,
                airline_id=airline.id,
                action="POLICY_DOCUMENT_FAILED",
                resource_type="policy_document",
                resource_id=doc.id,
                details=err_msg[:500],
            )
        )
        db.commit()

    db.refresh(doc)
    hydrated = (
        db.query(AirlinePolicyDocument)
        .options(joinedload(AirlinePolicyDocument.jobs))
        .filter(AirlinePolicyDocument.id == doc.id)
        .first()
    ) or doc
    return serialize_policy_document(hydrated)


def activate_policy_version(
    db: Session, *, doc_id: str, staff_user: User
) -> dict[str, Any]:
    doc = get_authorized_policy_doc(db, doc_id=doc_id, staff_user=staff_user)
    if doc.processing_status != "COMPLETED" or doc.chunk_count <= 0:
        raise ValueError("Only successfully processed policy documents can be activated.")

    siblings = (
        db.query(AirlinePolicyDocument)
        .filter(
            AirlinePolicyDocument.airline_id == doc.airline_id,
            AirlinePolicyDocument.scope == doc.scope,
            AirlinePolicyDocument.policy_category == doc.policy_category,
            AirlinePolicyDocument.document_name == doc.document_name,
            AirlinePolicyDocument.id != doc.id,
            AirlinePolicyDocument.is_active.is_(True),
        )
        .all()
    )
    for sib in siblings:
        sib.is_active = False
        sib.lifecycle_status = "ARCHIVED"
        db.query(AirlinePolicyChunk).filter(AirlinePolicyChunk.document_id == sib.id).update(
            {"is_active": False}
        )

    doc.is_active = True
    doc.lifecycle_status = "ACTIVE"
    db.query(AirlinePolicyChunk).filter(AirlinePolicyChunk.document_id == doc.id).update(
        {"is_active": True}
    )

    db.add(
        AuditLog(
            actor_id=staff_user.id,
            actor_role=staff_user.role,
            airline_id=staff_user.airline_id,
            action="POLICY_VERSION_ACTIVATED",
            resource_type="policy_document",
            resource_id=doc.id,
            details=f"doc={doc.document_name}, version={doc.version}",
        )
    )
    db.commit()
    db.refresh(doc)
    return serialize_policy_document(doc)


def archive_policy_version(
    db: Session, *, doc_id: str, staff_user: User
) -> dict[str, Any]:
    doc = get_authorized_policy_doc(db, doc_id=doc_id, staff_user=staff_user)
    doc.is_active = False
    doc.lifecycle_status = "ARCHIVED"
    db.query(AirlinePolicyChunk).filter(AirlinePolicyChunk.document_id == doc.id).update(
        {"is_active": False}
    )
    db.add(
        AuditLog(
            actor_id=staff_user.id,
            actor_role=staff_user.role,
            airline_id=staff_user.airline_id,
            action="POLICY_VERSION_ARCHIVED",
            resource_type="policy_document",
            resource_id=doc.id,
            details=f"doc={doc.document_name}, version={doc.version}",
        )
    )
    db.commit()
    db.refresh(doc)
    return serialize_policy_document(doc)
