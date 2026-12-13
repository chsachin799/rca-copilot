"""Markdown corpus loader and chunkers (fixed-window vs heading-aware)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

ChunkStrategy = Literal["fixed", "heading_aware"]


class Chunk(BaseModel):
    """Single indexed knowledge chunk with metadata for filtering and citation."""

    chunk_id: str
    doc_id: str
    doc_type: str
    service: str
    fault_area: str
    heading: str
    text: str
    source_path: str


def parse_markdown_with_frontmatter(path: Path) -> tuple[dict[str, str], str]:
    """Parse optional YAML frontmatter (`--- ... ---`) and return (metadata, body)."""
    raw = path.read_text(encoding="utf-8")
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            meta_raw = yaml.safe_load(parts[1]) or {}
            meta = {str(k): str(v) for k, v in meta_raw.items()}
            return meta, parts[2].strip()
    return {}, raw.strip()


def chunk_fixed(
    doc_id: str,
    meta: dict[str, str],
    body: str,
    source_path: str,
    *,
    chunk_size: int = 380,
    overlap: int = 80,
) -> list[Chunk]:
    """Split document text into fixed character windows with overlap."""
    clean = re.sub(r"\s+", " ", body).strip()
    if not clean:
        return []
    step = max(50, chunk_size - overlap)
    chunks: list[Chunk] = []
    idx = 0
    chunk_num = 0
    while idx < len(clean):
        window = clean[idx : idx + chunk_size].strip()
        if window:
            chunks.append(
                Chunk(
                    chunk_id=f"{doc_id}#fixed-{chunk_num}",
                    doc_id=doc_id,
                    doc_type=meta.get("doc_type", "unknown"),
                    service=meta.get("service", "all"),
                    fault_area=meta.get("fault_area", "unknown"),
                    heading="",
                    text=window,
                    source_path=source_path,
                )
            )
            chunk_num += 1
        if idx + chunk_size >= len(clean):
            break
        idx += step
    return chunks


def chunk_heading_aware(
    doc_id: str,
    meta: dict[str, str],
    body: str,
    source_path: str,
    *,
    max_chars: int = 650,
) -> list[Chunk]:
    """Split Markdown by headings, preserving document title + section context."""
    lines = body.splitlines()
    doc_title = doc_id
    sections: list[tuple[str, list[str]]] = []
    current_heading = ""
    current_lines: list[str] = []

    for line in lines:
        if line.startswith("# "):
            doc_title = line[2:].strip()
            continue
        if line.startswith("## ") or line.startswith("### "):
            if current_lines:
                sections.append((current_heading or "Overview", current_lines))
                current_lines = []
            current_heading = line.lstrip("# ").strip()
        else:
            current_lines.append(line)

    if current_lines:
        sections.append((current_heading or "Overview", current_lines))
    if not sections:
        sections = [("Overview", [body])]

    chunks: list[Chunk] = []
    for sec_idx, (heading, sec_lines) in enumerate(sections):
        sec_text = "\n".join(sec_lines).strip()
        if not sec_text:
            continue
        prefix = f"{doc_title} | {heading}\n"
        if len(sec_text) <= max_chars:
            chunks.append(
                Chunk(
                    chunk_id=f"{doc_id}#sec-{sec_idx}",
                    doc_id=doc_id,
                    doc_type=meta.get("doc_type", "unknown"),
                    service=meta.get("service", "all"),
                    fault_area=meta.get("fault_area", "unknown"),
                    heading=heading,
                    text=f"{prefix}{sec_text}",
                    source_path=source_path,
                )
            )
        else:
            for start in range(0, len(sec_text), max_chars - 80):
                sub = sec_text[start : start + max_chars].strip()
                if sub:
                    chunks.append(
                        Chunk(
                            chunk_id=f"{doc_id}#sec-{sec_idx}-{start}",
                            doc_id=doc_id,
                            doc_type=meta.get("doc_type", "unknown"),
                            service=meta.get("service", "all"),
                            fault_area=meta.get("fault_area", "unknown"),
                            heading=heading,
                            text=f"{prefix}{sub}",
                            source_path=source_path,
                        )
                    )
    return chunks


def load_and_chunk_corpus(
    knowledge_dir: Path,
    strategy: ChunkStrategy = "heading_aware",
) -> list[Chunk]:
    """Load all markdown files under knowledge_dir and chunk using selected strategy."""
    chunks: list[Chunk] = []
    for path in sorted(knowledge_dir.rglob("*.md")):
        meta, body = parse_markdown_with_frontmatter(path)
        doc_id = meta.get("id") or path.stem
        rel_path = str(path.relative_to(knowledge_dir.parent)).replace("\\", "/")
        if strategy == "fixed":
            chunks.extend(chunk_fixed(doc_id, meta, body, rel_path))
        else:
            chunks.extend(chunk_heading_aware(doc_id, meta, body, rel_path))
    return chunks
