"""Airline Staff PDF Policy Knowledge Base API routes (strict tenant isolation)."""

from __future__ import annotations

from app.agent.embeddings import embedding_client
from app.core.database import get_db
from app.core.security import require_staff_airline
from app.models.entities import AirlinePolicyChunk, User
from app.services.policy_service import (
    activate_policy_version,
    archive_policy_version,
    get_authorized_policy_doc,
    ingest_policy_pdf,
    list_policy_documents_for_staff,
    read_stored_pdf_bytes,
    serialize_policy_document,
)
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

router = APIRouter(prefix="/ops/policies", tags=["Airline Policy Knowledge Base"])
staff_only = require_staff_airline


@router.get("")
def list_airline_policies(
    include_regulatory: bool = True,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    return {
        "airline_id": staff_user.airline_id,
        "airline_code": staff_user.airline.code,
        "airline_name": staff_user.airline.name,
        "embedding_provider": embedding_client.check_status(),
        "documents": list_policy_documents_for_staff(
            db, staff_user=staff_user, include_regulatory=include_regulatory
        ),
    }


@router.post("/upload", status_code=201)
async def upload_airline_policy_pdf(
    file: UploadFile = File(...),
    policy_category: str = Form("GENERAL"),
    document_name: str = Form(""),
    effective_date: str = Form(""),
    scope: str = Form("AIRLINE"),
    activate_on_success: bool = Form(True),
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    raw_bytes = await file.read()
    try:
        doc = ingest_policy_pdf(
            db,
            staff_user=staff_user,
            airline=staff_user.airline,
            filename=file.filename or "policy.pdf",
            content_type=file.content_type,
            file_bytes=raw_bytes,
            policy_category=policy_category,
            document_name=document_name or None,
            effective_date=effective_date or None,
            scope=scope,
            activate_on_success=activate_on_success,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return doc


@router.get("/{doc_id}")
def get_policy_document_detail(
    doc_id: str,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    try:
        doc = get_authorized_policy_doc(
            db, doc_id=doc_id, staff_user=staff_user, allow_regulatory_read=True
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    chunks = (
        db.query(AirlinePolicyChunk)
        .filter(AirlinePolicyChunk.document_id == doc.id)
        .order_by(AirlinePolicyChunk.chunk_index.asc())
        .limit(40)
        .all()
    )
    return {
        "document": serialize_policy_document(doc),
        "chunks": [
            {
                "id": c.id,
                "chunk_index": c.chunk_index,
                "page_range": c.page_range,
                "section_heading": c.section_heading,
                "chunk_text": c.chunk_text,
                "token_estimate": c.token_estimate,
                "is_active": c.is_active,
            }
            for c in chunks
        ],
    }


@router.post("/{doc_id}/activate")
def activate_policy(
    doc_id: str,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    try:
        return activate_policy_version(db, doc_id=doc_id, staff_user=staff_user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{doc_id}/archive")
def archive_policy(
    doc_id: str,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    try:
        return archive_policy_version(db, doc_id=doc_id, staff_user=staff_user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{doc_id}/download")
def download_policy_pdf(
    doc_id: str,
    staff_user: User = Depends(staff_only),
    db: Session = Depends(get_db),
):
    try:
        doc = get_authorized_policy_doc(
            db, doc_id=doc_id, staff_user=staff_user, allow_regulatory_read=True
        )
        content = read_stored_pdf_bytes(doc)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    safe_name = f"{doc.airline_code}_{doc.document_name}_v{doc.version}.pdf".replace(" ", "_")
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )
