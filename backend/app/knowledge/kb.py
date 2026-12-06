"""Company knowledge base: ingestion, versioning, embeddings and permission-aware retrieval (RAG)."""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Agent, KnowledgeChunk, KnowledgeDoc, Project

settings = get_settings()
CATEGORIES = [
    "company", "identity", "profile", "standards", "guidelines", "projects", "clients", "tenders", "pricing",
    "templates", "marketing", "lessons", "sops", "decisions", "deliverables",
]
CONF_RANK = {"public": 0, "internal": 1, "confidential": 2, "restricted": 3}
_TOKEN = re.compile(r"[\w؀-ۿ]+", re.UNICODE)
_AR_NORMALISE = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ـ": ""})


# ---------------------------------------------------------------- embeddings
def _tokens(text: str) -> list[str]:
    return [t.lower().translate(_AR_NORMALISE) for t in _TOKEN.findall(text)]


def hash_embed(text: str, dim: int | None = None) -> list[float]:
    """Deterministic, offline feature-hashing embedding (unigrams + bigrams, signed, L2-normalised).
    Lexical rather than semantic; use EMBEDDING_PROVIDER=voyage for semantic retrieval."""
    dim = dim or settings.embedding_dim
    vec = [0.0] * dim
    toks = _tokens(text)
    feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
    for f in feats:
        h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
        vec[h % dim] += 1.0 if (h >> 63) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed(texts: list[str], input_type: str = "document") -> list[list[float]]:
    if settings.embedding_provider == "voyage" and settings.voyage_api_key:
        r = httpx.post(
            "https://api.voyageai.com/v1/embeddings",
            headers={"Authorization": f"Bearer {settings.voyage_api_key}"},
            json={"input": texts, "model": "voyage-3-lite", "input_type": input_type,
                  "output_dimension": settings.embedding_dim},
            timeout=60,
        )
        r.raise_for_status()
        return [d["embedding"] for d in r.json()["data"]]
    return [hash_embed(t) for t in texts]


# ---------------------------------------------------------------- chunking & ingestion
def chunk_text(text: str, max_chars: int = 1200, overlap: int = 150) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in paras:
        if len(buf) + len(p) + 2 <= max_chars:
            buf = f"{buf}\n\n{p}" if buf else p
            continue
        if buf:
            chunks.append(buf)
        while len(p) > max_chars:
            chunks.append(p[:max_chars])
            p = p[max_chars - overlap:]
        buf = (chunks[-1][-overlap:] + "\n\n" + p) if chunks and overlap else p
    if buf:
        chunks.append(buf)
    return chunks or [text[:max_chars]]


def ingest(
    db: Session, *, title: str, content: str, category: str, source: str = "manual",
    project_id: int | None = None, confidentiality: str = "internal", access_departments: list[str] | None = None,
    tags: list[str] | None = None, language: str = "en", status: str = "approved",
    document_version_id: int | None = None, supersedes: KnowledgeDoc | None = None,
) -> KnowledgeDoc:
    if category not in CATEGORIES:
        raise ValueError(f"Unknown knowledge category {category}")
    version = 1
    if supersedes is not None:
        version = supersedes.version + 1
        supersedes.status = "superseded"
    doc = KnowledgeDoc(
        title=title, content=content, category=category, source=source, project_id=project_id,
        confidentiality=confidentiality, access_departments=access_departments, tags=tags or [],
        language=language, status=status, version=version, document_version_id=document_version_id,
        supersedes_id=supersedes.id if supersedes else None,
    )
    db.add(doc)
    db.flush()
    chunks = chunk_text(content)
    for i, (c, e) in enumerate(zip(chunks, embed(chunks))):
        db.add(KnowledgeChunk(kdoc_id=doc.id, ord=i, content=c, embedding=e))
    db.flush()
    return doc


# ---------------------------------------------------------------- permission-aware retrieval
@dataclass
class Hit:
    kdoc_id: int
    title: str
    category: str
    version: int
    content: str
    score: float
    project_id: int | None

    def citation(self) -> str:
        return f"[KB-{self.kdoc_id}: {self.title} v{self.version}]"

    def as_dict(self) -> dict[str, Any]:
        return {"kb_id": self.kdoc_id, "title": self.title, "category": self.category, "version": self.version,
                "score": round(self.score, 4), "citation": self.citation(), "excerpt": self.content}


def access_filter(agent: Agent | None, user_role: str | None = None):
    """SQLAlchemy conditions restricting KnowledgeDoc visibility to an agent's scope."""
    conds = [KnowledgeDoc.status == "approved"]
    if agent is None:
        if user_role == "ceo":
            return conds
        allowed = [c for c, r in CONF_RANK.items() if r <= CONF_RANK["confidential"]]
        return conds + [KnowledgeDoc.confidentiality.in_(allowed)]
    perms = agent.permissions or {}
    cats = perms.get("kb_categories", [])
    if "*" not in cats:
        conds.append(KnowledgeDoc.category.in_(cats or ["__none__"]))
    max_rank = CONF_RANK.get(perms.get("max_confidentiality", "internal"), 1)
    conds.append(KnowledgeDoc.confidentiality.in_([c for c, r in CONF_RANK.items() if r <= max_rank]))
    conds.append(or_(KnowledgeDoc.access_departments.is_(None),
                     KnowledgeDoc.access_departments.contains([agent.department])))
    return conds


def can_access_project(agent: Agent | None, project: Project | None) -> bool:
    if agent is None or project is None:
        return True
    if project.access_departments and agent.department not in project.access_departments \
            and agent.department not in ("project_management", "executive"):
        return False
    max_rank = CONF_RANK.get((agent.permissions or {}).get("max_confidentiality", "internal"), 1)
    return CONF_RANK.get(project.confidentiality, 1) <= max_rank


def search(db: Session, query: str, *, agent: Agent | None = None, user_role: str | None = None,
           category: str | None = None, project_id: int | None = None, k: int = 6) -> list[Hit]:
    qvec = embed([query], input_type="query")[0]
    dist = KnowledgeChunk.embedding.cosine_distance(qvec)
    stmt = (
        select(KnowledgeChunk, KnowledgeDoc, dist.label("dist"))
        .join(KnowledgeDoc, KnowledgeDoc.id == KnowledgeChunk.kdoc_id)
        .where(*access_filter(agent, user_role))
    )
    if category:
        stmt = stmt.where(KnowledgeDoc.category == category)
    if project_id:
        stmt = stmt.where(or_(KnowledgeDoc.project_id == project_id, KnowledgeDoc.project_id.is_(None)))
    rows = db.execute(stmt.order_by(dist).limit(k * 4)).all()
    # project-level restriction for agents
    hits: list[Hit] = []
    seen: dict[int, int] = {}
    qtoks = set(_tokens(query))
    for chunk, doc, d in rows:
        if doc.project_id and agent is not None and not can_access_project(agent, db.get(Project, doc.project_id)):
            continue
        lexical = len(qtoks & set(_tokens(chunk.content))) / (len(qtoks) or 1)
        score = (1 - float(d)) * 0.7 + lexical * 0.3
        if seen.get(doc.id, 0) >= 2:
            continue
        seen[doc.id] = seen.get(doc.id, 0) + 1
        hits.append(Hit(doc.id, doc.title, doc.category, doc.version, chunk.content, score, doc.project_id))
    hits.sort(key=lambda h: h.score, reverse=True)
    return [h for h in hits[:k] if h.score > 0.05]
