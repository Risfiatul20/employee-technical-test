"""Persistent local vector store with hybrid retrieval and grounded answers.

Retrieval is TF-IDF cosine over a corpus scoped by RBAC. When Gemini embeddings
are available they are blended in (70% dense / 30% sparse); otherwise the local
score is used alone so RAG always works offline.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Any

from . import db, llm
from .config import settings

TOKEN_RE = re.compile(r"[a-z0-9]+")
MIN_SCORE = 0.10
TOP_K = 4

STOPWORDS = {
    "ada", "adalah", "akan", "atau", "bagaimana", "berapa", "dalam", "dan", "dari",
    "dengan", "di", "itu", "ini", "juga", "ke", "kepada", "kami", "kapan", "kita",
    "oleh", "pada", "saat", "saya", "sebagai", "sudah", "telah", "terhadap", "untuk",
    "yang", "a", "an", "about", "all", "and", "any", "are", "be", "been", "by",
    "do", "does", "for", "from", "has", "have", "how", "in", "is", "it", "list",
    "me", "of", "on", "or", "please", "show", "that", "the", "there", "this", "to",
    "was", "were", "what", "when", "which", "with",
}

CATEGORY_LABELS = {
    "completed": {"id": "Selesai", "en": "Completed"},
    "in_progress": {"id": "Sedang dikerjakan", "en": "In progress"},
    "pending": {"id": "Belum dikerjakan", "en": "Pending"},
    "blockers": {"id": "Kendala", "en": "Blockers"},
}


def tokenize(text: str) -> list[str]:
    return [
        token
        for token in TOKEN_RE.findall(text.lower())
        if len(token) > 1 and token not in STOPWORDS
    ]


def term_counts(text: str) -> dict[str, int]:
    return dict(Counter(tokenize(text)))


def build_chunk(report: dict[str, Any]) -> str:
    parts = [f"Project: {report.get('project') or 'Unspecified'}"]
    for key in ("completed", "in_progress", "pending", "blockers"):
        parts.append(f"{key.replace('_', ' ').title()}: " + "; ".join(report.get(key) or []))
    text = report.get("report_text")
    if text:
        parts.append(f"Report: {text}")
    return "\n".join(parts)


def index_report(report_id: int, report: dict[str, Any]) -> None:
    chunk = build_chunk(report)
    db.upsert_vector(report_id, chunk, term_counts(chunk), llm.embed_text(chunk))


def _weighted(counts: dict[str, int], idf: dict[str, float]) -> dict[str, float]:
    return {term: (1 + math.log(freq)) * idf.get(term, 1.0) for term, freq in counts.items()}


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    shared = set(left) & set(right)
    numerator = sum(left[term] * right[term] for term in shared)
    if numerator <= 0:
        return 0.0
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if not left_norm or not right_norm:
        return 0.0
    return numerator / (left_norm * right_norm)


def _coverage(query: dict[str, float], document: dict[str, float]) -> float:
    """Share of the question's weight that the document actually contains.

    Pure cosine punishes long report chunks, so short questions such as
    "list all pending tasks" would never clear the threshold.
    """
    total = sum(query.values())
    if not total:
        return 0.0
    matched = sum(weight for term, weight in query.items() if term in document)
    return matched / total


def _cosine_dense(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


def _load(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


def search(scope: dict[str, Any], question: str, k: int = TOP_K) -> list[dict[str, Any]]:
    rows = db.vector_rows(scope)
    if not rows:
        return []
    query_counts = term_counts(question)
    if not query_counts:
        return []

    documents: list[tuple[Any, dict[str, int], list[float] | None]] = []
    for row in rows:
        counts = _load(row["tokens_json"]) or {}
        documents.append((row, counts, _load(row["embedding_json"])))

    document_frequency: Counter[str] = Counter()
    for _, counts, _ in documents:
        document_frequency.update(set(counts))
    total = len(documents)
    idf = {
        term: math.log((1 + total) / (1 + freq)) + 1.0
        for term, freq in document_frequency.items()
    }

    query_vector = _weighted(query_counts, idf)
    query_embedding = llm.embed_text(question)

    results: list[dict[str, Any]] = []
    for row, counts, embedding in documents:
        document_vector = _weighted(counts, idf)
        sparse = 0.5 * _cosine(query_vector, document_vector) + 0.5 * _coverage(
            query_vector, document_vector
        )
        dense = (
            _cosine_dense(query_embedding, embedding)
            if query_embedding and embedding
            else None
        )
        score = 0.7 * dense + 0.3 * sparse if dense is not None else sparse
        if score < MIN_SCORE:
            continue
        results.append(
            {
                "report_id": row["id"],
                "project": row["project"],
                "score": round(score, 3),
                "chunk": row["chunk_text"],
                "analysis": {
                    "completed": _load(row["completed_json"]) or [],
                    "in_progress": _load(row["in_progress_json"]) or [],
                    "pending": _load(row["pending_json"]) or [],
                    "blockers": _load(row["blockers_json"]) or [],
                },
            }
        )

    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:k]


def _mentioned_projects(question: str, candidates: list[dict[str, Any]]) -> set[str]:
    lowered = question.lower()
    return {
        (item["project"] or "").lower()
        for item in candidates
        if item["project"] and (item["project"] or "").lower() in lowered
    }


def _is_english(question: str) -> bool:
    return bool(re.search(r"\b(what|which|list|show|are|is|does|do|the|report|reports)\b", question, re.I))


def _intent(question: str) -> str:
    lowered = question.lower()
    if re.search(r"blocker|kendala|hambatan|penghambat|blocked", lowered):
        return "blockers"
    if re.search(r"pending|belum|outstanding|not done", lowered):
        return "pending"
    if re.search(r"progress|berjalan|dikerjakan|ongoing|wip", lowered):
        return "in_progress"
    if re.search(r"completed|selesai|done|finished", lowered):
        return "completed"
    return "summary"


def mock_answer(question: str, hits: list[dict[str, Any]]) -> str:
    english = _is_english(question)
    if not hits:
        return (
            "No stored report in your scope contains that information. "
            "Try naming a project code such as CIT-30."
            if english
            else "Tidak ada laporan dalam cakupan Anda yang memuat informasi tersebut. "
            "Coba sebutkan kode project, misalnya CIT-30."
        )

    intent = _intent(question)
    lines: list[str] = [
        (
            f"Based on {len(hits)} stored report(s) in scope:"
            if english
            else f"Berdasarkan {len(hits)} laporan tersimpan di cakupan Anda:"
        ),
        "",
    ]

    if intent == "summary":
        for hit in hits:
            project = hit["project"] or "Unspecified"
            lines.append(f"{project} [Report #{hit['report_id']} · {project}]")
            for key in ("completed", "in_progress", "pending", "blockers"):
                items = hit["analysis"][key]
                if items:
                    label = CATEGORY_LABELS[key]["en" if english else "id"]
                    lines.append(f"- {label}: " + "; ".join(items))
            lines.append("")
        return "\n".join(lines).strip()

    used = [hit for hit in hits if hit["analysis"][intent]]
    if not used:
        label = CATEGORY_LABELS[intent]["en" if english else "id"].lower()
        return (
            f"No {label} were found in the stored reports relevant to this question."
            if english
            else f"Tidak ditemukan {label} pada laporan yang relevan dengan pertanyaan ini."
        )

    label = CATEGORY_LABELS[intent]["en" if english else "id"]
    for hit in used:
        project = hit["project"] or "Unspecified"
        items = hit["analysis"][intent]
        lines.append(f"{project} · {label} ({len(items)}) — [Report #{hit['report_id']} · {project}]")
        lines.extend(f"- {item}" for item in items)
        lines.append("")
    return "\n".join(lines).strip()


def _context_blocks(hits: list[dict[str, Any]]) -> str:
    blocks = []
    for hit in hits:
        project = hit["project"] or "Unspecified"
        blocks.append(
            f'<report id="{hit["report_id"]}" project="{project}">\n{hit["chunk"]}\n</report>'
        )
    return "\n\n".join(blocks)


def retrieve(scope: dict[str, Any], question: str) -> list[dict[str, Any]]:
    hits = search(scope, question)
    mentioned = _mentioned_projects(question, hits)
    if mentioned:
        hits = [hit for hit in hits if (hit["project"] or "").lower() in mentioned]
    return hits


def chat(scope: dict[str, Any], question: str) -> dict[str, Any]:
    history = db.recent_chat(scope)
    hits = retrieve(scope, question)

    db.save_chat_message(
        user_id=scope.get("user_id"),
        session_id=scope.get("session_id"),
        role="user",
        content=question,
    )

    mode = "mock"
    answer = mock_answer(question, hits)
    if hits and settings.resolved_llm_mode == "live":
        try:
            answer = llm.generate_rag_answer(question, _context_blocks(hits), history)
            mode = "live"
        except (llm.LLMUnavailable, llm.LLMInvalidOutput):
            # Retrieval still produced a grounded, source-cited answer.
            answer = mock_answer(question, hits)

    citations = [
        {
            "report_id": hit["report_id"],
            "project": hit["project"],
            "score": hit["score"],
        }
        for hit in hits
    ]
    db.save_chat_message(
        user_id=scope.get("user_id"),
        session_id=scope.get("session_id"),
        role="assistant",
        content=answer,
        citations=citations,
    )
    return {"answer": answer, "citations": citations, "llm_mode": mode}
