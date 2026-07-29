from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from collections import Counter
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeSnapshot,
    utcnow,
)

logger = logging.getLogger("yenz.knowledge")

SPLIT_STRATEGIES = {"PARAGRAPH", "FIXED", "MARKDOWN_HEADING"}


def validate_split_config(strategy: str, chunk_size: int, overlap: int) -> None:
    if strategy not in SPLIT_STRATEGIES:
        raise ValueError("切分策略必须是 PARAGRAPH、FIXED 或 MARKDOWN_HEADING")
    if not 100 <= chunk_size <= 4000:
        raise ValueError("固定长度必须在 100–4000 字符之间")
    if not 0 <= overlap < chunk_size:
        raise ValueError("重叠长度必须大于等于 0 且小于固定长度")


def split_content(
    content: str,
    strategy: str,
    chunk_size: int = 800,
    overlap: int = 100,
) -> list[dict[str, Any]]:
    validate_split_config(strategy, chunk_size, overlap)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise ValueError("文档没有可切分文字")
    if strategy == "FIXED":
        return _fixed_chunks(normalized, chunk_size, overlap)
    if strategy == "MARKDOWN_HEADING":
        return _markdown_chunks(normalized, chunk_size, overlap)
    paragraphs = [
        item.strip()
        for item in re.split(r"\n\s*\n+", normalized)
        if item.strip()
    ]
    return [
        {"content": paragraph, "heading_path": [], "ordinal": index}
        for index, paragraph in enumerate(paragraphs)
    ]


def rechunk_document(
    db: Session,
    document: KnowledgeDocument,
    strategy: str,
    chunk_size: int,
    overlap: int,
) -> list[KnowledgeChunk]:
    raw_chunks = split_content(document.content, strategy, chunk_size, overlap)
    db.execute(
        delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
    )
    chunks: list[KnowledgeChunk] = []
    for item in raw_chunks:
        chunk = KnowledgeChunk(
            document_id=document.id,
            application_id=document.application_id,
            ordinal=item["ordinal"],
            heading_path=item["heading_path"],
            content=item["content"],
            metadata_json={
                "document_name": document.original_name,
                "source_date": (
                    document.source_date.isoformat() if document.source_date else None
                ),
                "tags": document.tags or [],
            },
        )
        db.add(chunk)
        chunks.append(chunk)
    document.split_strategy = strategy
    document.chunk_size = chunk_size
    document.overlap = overlap
    document.chunk_count = len(chunks)
    document.indexed_at = utcnow()
    document.status = "READY"
    db.flush()
    return chunks


def search_knowledge(
    db: Session,
    application_id: str,
    question: str,
    *,
    top_k: int = 5,
    filters: dict[str, Any] | None = None,
    snapshot_id: str | None = None,
) -> list[dict[str, Any]]:
    query_tokens = _tokens(question)
    if not query_tokens:
        return []
    filtered = _collect_candidates(db, application_id, filters, snapshot_id)
    document_frequency = Counter(
        token
        for item in filtered
        for token in set(_tokens(str(item.get("content", ""))))
    )
    scored: list[tuple[float, dict[str, Any]]] = []
    total = max(len(filtered), 1)
    for item in filtered:
        content_tokens = Counter(_tokens(str(item.get("content", ""))))
        score = 0.0
        for token, query_count in query_tokens.items():
            if not content_tokens[token]:
                continue
            inverse_frequency = math.log(
                1 + total / (1 + document_frequency[token])
            )
            score += (
                min(query_count, content_tokens[token])
                * (1 + inverse_frequency)
            )
        if score <= 0:
            continue
        length_normalizer = 1 + math.log(1 + sum(content_tokens.values()))
        scored.append((score / length_normalizer, item))
    scored.sort(
        key=lambda pair: (
            -pair[0],
            str(pair[1].get("document_name", "")),
            int(pair[1].get("ordinal", 0)),
        )
    )
    return _format_results(scored[: max(1, min(top_k, 20))], snapshot_id, "TERM")


async def search_knowledge_semantic(
    db: Session,
    application_id: str,
    question: str,
    *,
    top_k: int = 5,
    filters: dict[str, Any] | None = None,
    snapshot_id: str | None = None,
) -> list[dict[str, Any]] | None:
    """Embedding-based retrieval over the same candidate set.

    Returns None when embeddings are not configured or the call fails, so
    callers honestly fall back to deterministic term scoring — results never
    pretend to be vector search when they are not.
    """
    from app.services.model_provider import (
        ProviderError,
        cosine_similarity,
        embed_texts,
        embedding_configured,
    )

    if not embedding_configured():
        return None
    candidates = _collect_candidates(db, application_id, filters, snapshot_id)
    if not candidates or not question.strip():
        return []
    texts = [question, *[str(item.get("content", ""))[:2000] for item in candidates]]
    try:
        vectors = await embed_texts(texts)
    except ProviderError as exc:
        logger.warning("Embedding retrieval unavailable, falling back: %s", exc)
        return None
    if len(vectors) != len(texts):
        return None
    query_vector = vectors[0]
    scored = [
        (cosine_similarity(query_vector, vectors[index + 1]), item)
        for index, item in enumerate(candidates)
    ]
    scored = [pair for pair in scored if pair[0] > 0]
    scored.sort(
        key=lambda pair: (
            -pair[0],
            str(pair[1].get("document_name", "")),
            int(pair[1].get("ordinal", 0)),
        )
    )
    return _format_results(scored[: max(1, min(top_k, 20))], snapshot_id, "SEMANTIC")


def _collect_candidates(
    db: Session,
    application_id: str,
    filters: dict[str, Any] | None,
    snapshot_id: str | None,
) -> list[dict[str, Any]]:
    normalized_filters = filters or {}
    if snapshot_id:
        snapshot = db.get(KnowledgeSnapshot, snapshot_id)
        if not snapshot or snapshot.application_id != application_id:
            raise ValueError("知识快照不存在或不属于当前应用")
        candidates = list(snapshot.chunks or [])
    else:
        rows = db.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(
                KnowledgeDocument,
                KnowledgeDocument.id == KnowledgeChunk.document_id,
            )
            .where(
                KnowledgeChunk.application_id == application_id,
                KnowledgeDocument.deleted_at.is_(None),
                KnowledgeDocument.status == "READY",
            )
            .order_by(KnowledgeDocument.original_name, KnowledgeChunk.ordinal)
        ).all()
        candidates = [
            {
                "id": chunk.id,
                "document_id": document.id,
                "document_name": document.original_name,
                "ordinal": chunk.ordinal,
                "heading_path": chunk.heading_path or [],
                "content": chunk.content,
                "source_date": (
                    document.source_date.isoformat() if document.source_date else None
                ),
                "tags": document.tags or [],
            }
            for chunk, document in rows
        ]
    return [item for item in candidates if _matches_filters(item, normalized_filters)]


def _format_results(
    scored: list[tuple[float, dict[str, Any]]],
    snapshot_id: str | None,
    retrieval_mode: str,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for index, (score, item) in enumerate(scored, 1):
        heading = [str(part) for part in item.get("heading_path", [])]
        results.append(
            {
                "rank": index,
                "chunk_id": item.get("id"),
                "document_id": item.get("document_id"),
                "document_name": item.get("document_name"),
                "ordinal": item.get("ordinal"),
                "heading_path": heading,
                "content": item.get("content"),
                "score": round(score, 6),
                "source_date": item.get("source_date"),
                "tags": item.get("tags", []),
                "citation": {
                    "label": f"[{index}]",
                    "document_name": item.get("document_name"),
                    "location": (
                        " / ".join(heading)
                        if heading
                        else f"第 {int(item.get('ordinal', 0)) + 1} 段"
                    ),
                },
                "snapshot_id": snapshot_id,
                "retrieval_mode": retrieval_mode,
            }
        )
    return results


def create_knowledge_snapshot(
    db: Session,
    application_id: str,
    version_id: str,
    user_id: str,
) -> KnowledgeSnapshot:
    documents = list(
        db.scalars(
            select(KnowledgeDocument)
            .where(
                KnowledgeDocument.application_id == application_id,
                KnowledgeDocument.deleted_at.is_(None),
                KnowledgeDocument.status == "READY",
            )
            .order_by(KnowledgeDocument.original_name, KnowledgeDocument.id)
        )
    )
    document_payload = [
        {
            "id": item.id,
            "document_name": item.original_name,
            "sha256": item.sha256,
            "tags": item.tags or [],
            "source_date": item.source_date.isoformat() if item.source_date else None,
            "split_strategy": item.split_strategy,
            "chunk_size": item.chunk_size,
            "overlap": item.overlap,
            "chunk_count": item.chunk_count,
        }
        for item in documents
    ]
    ids = [item.id for item in documents]
    chunk_rows = (
        list(
            db.scalars(
                select(KnowledgeChunk)
                .where(KnowledgeChunk.document_id.in_(ids))
                .order_by(KnowledgeChunk.document_id, KnowledgeChunk.ordinal)
            )
        )
        if ids
        else []
    )
    lookup = {item.id: item for item in documents}
    chunks = [
        {
            "id": item.id,
            "document_id": item.document_id,
            "document_name": lookup[item.document_id].original_name,
            "ordinal": item.ordinal,
            "heading_path": item.heading_path or [],
            "content": item.content,
            "source_date": (
                lookup[item.document_id].source_date.isoformat()
                if lookup[item.document_id].source_date
                else None
            ),
            "tags": lookup[item.document_id].tags or [],
        }
        for item in chunk_rows
    ]
    canonical = json.dumps(
        {"documents": document_payload, "chunks": chunks},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    snapshot = KnowledgeSnapshot(
        application_id=application_id,
        version_id=version_id,
        documents=document_payload,
        chunks=chunks,
        sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        created_by=user_id,
    )
    db.add(snapshot)
    db.flush()
    return snapshot


def _fixed_chunks(
    content: str, chunk_size: int, overlap: int
) -> list[dict[str, Any]]:
    step = chunk_size - overlap
    chunks: list[dict[str, Any]] = []
    for start in range(0, len(content), step):
        text = content[start : start + chunk_size].strip()
        if text:
            chunks.append(
                {
                    "content": text,
                    "heading_path": [],
                    "ordinal": len(chunks),
                }
            )
        if start + chunk_size >= len(content):
            break
    return chunks


def _markdown_chunks(
    content: str, chunk_size: int, overlap: int
) -> list[dict[str, Any]]:
    headings: list[str] = []
    current_lines: list[str] = []
    sections: list[tuple[list[str], str]] = []

    def flush() -> None:
        text = "\n".join(current_lines).strip()
        if text:
            sections.append((list(headings), text))
        current_lines.clear()

    for line in content.splitlines():
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match:
            flush()
            level = len(match.group(1))
            headings[level - 1 :] = []
            while len(headings) < level - 1:
                headings.append("")
            headings.append(match.group(2).strip())
        else:
            current_lines.append(line)
    flush()
    if not sections:
        return _fixed_chunks(content, chunk_size, overlap)
    results: list[dict[str, Any]] = []
    for heading_path, text in sections:
        for piece in _fixed_chunks(text, chunk_size, overlap):
            results.append(
                {
                    "content": piece["content"],
                    "heading_path": [item for item in heading_path if item],
                    "ordinal": len(results),
                }
            )
    return results


def _tokens(value: str) -> Counter[str]:
    lowered = value.lower()
    words = re.findall(r"[a-z0-9_]{2,}", lowered)
    chinese_sequences = re.findall(r"[\u4e00-\u9fff]+", lowered)
    chinese: list[str] = []
    for sequence in chinese_sequences:
        if len(sequence) == 1:
            chinese.append(sequence)
        else:
            chinese.extend(
                sequence[index : index + 2]
                for index in range(len(sequence) - 1)
            )
    return Counter([*words, *chinese])


def _matches_filters(item: dict[str, Any], filters: dict[str, Any]) -> bool:
    filenames = {
        str(value)
        for value in filters.get("file_names", [])
        if str(value).strip()
    }
    if filenames and str(item.get("document_name")) not in filenames:
        return False
    required_tags = {
        str(value) for value in filters.get("tags", []) if str(value).strip()
    }
    item_tags = {str(value) for value in item.get("tags", [])}
    if required_tags and not required_tags.intersection(item_tags):
        return False
    source_date = _date_value(item.get("source_date"))
    date_from = _date_value(filters.get("date_from"))
    date_to = _date_value(filters.get("date_to"))
    if date_from and (not source_date or source_date < date_from):
        return False
    if date_to and (not source_date or source_date > date_to):
        return False
    return True


def _date_value(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(
            tzinfo=None
        )
    except ValueError:
        return None
