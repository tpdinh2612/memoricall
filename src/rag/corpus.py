"""Parse only policy/*.md; preserve original bytes, section IDs and provenance."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from src.rag.models import CorpusError, Parent, Span

PARSER_REVISION = "btc-markdown/1"
HEADING = re.compile(r"^## \[([A-Z]+(?:-[A-Z]+)*-[0-9]{2})\] (\S.*?)[\r\n]*$")
SOURCE_PATH = re.compile(r"^policy/[a-zA-Z0-9_.-]+\.md$")


def source_file(root: Path, source_path: str) -> Path:
    if not SOURCE_PATH.fullmatch(source_path):
        raise CorpusError("SOURCE_OUTSIDE_ALLOWLIST")
    policy = root / "policy"
    path = root / source_path
    if policy.is_symlink() or path.is_symlink():
        raise CorpusError("SYMLINK_SOURCE_FORBIDDEN")
    if path.resolve().parent != policy.resolve():
        raise CorpusError("SOURCE_OUTSIDE_ALLOWLIST")
    if not path.is_file():
        raise CorpusError("SOURCE_MISSING")
    return path


def parse_bytes(data: bytes, source_path: str) -> tuple[Parent, ...]:
    if not SOURCE_PATH.fullmatch(source_path):
        raise CorpusError("SOURCE_OUTSIDE_ALLOWLIST")
    try:
        lines = data.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError as exc:
        raise CorpusError("SOURCE_NOT_UTF8") from exc
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line.encode("utf-8")))
    headings = []
    for index, line in enumerate(lines):
        if line.startswith("## ") or line.rstrip() == "##":
            match = HEADING.fullmatch(line)
            if not match:
                raise CorpusError("MISSING_OR_INVALID_PARENT_ID")
            headings.append((index, match[1], match[2]))
    if not headings or not any(line.startswith("# ") for line in lines[: headings[0][0]]):
        raise CorpusError("MISSING_DOCUMENT_HEADER_OR_PARENTS")
    if len({h[1] for h in headings}) != len(headings):
        raise CorpusError("DUPLICATE_PARENT_ID")
    source_hash = hashlib.sha256(data).hexdigest()

    def span(start: int, end: int) -> Span:
        return Span(source_path, source_hash, offsets[start], offsets[end], start + 1, end)

    header_end = headings[0][0]
    header = "".join(lines[:header_end])
    parents = []
    for ordinal, (start, parent_id, title) in enumerate(headings):
        end = headings[ordinal + 1][0] if ordinal + 1 < len(headings) else len(lines)
        body = "".join(lines[start + 1 : end])
        if not body.strip():
            raise CorpusError("EMPTY_PARENT")
        parents.append(
            Parent(
                parent_id,
                title,
                header,
                body,
                lines[start],
                span(start, end),
                span(0, header_end),
                span(start + 1, end),
            )
        )
    return tuple(parents)


def read_corpus(root: Path) -> tuple[Parent, ...]:
    policy = root / "policy"
    if not policy.is_dir() or policy.is_symlink():
        raise CorpusError("POLICY_DIRECTORY_MISSING_OR_UNSAFE")
    parents = []
    for path in sorted(policy.glob("*.md")):
        name = "policy/" + path.name
        parents.extend(parse_bytes(source_file(root, name).read_bytes(), name))
    if not parents:
        raise CorpusError("EMPTY_CORPUS")
    if len({p.parent_chunk_id for p in parents}) != len(parents):
        raise CorpusError("DUPLICATE_PARENT_ID")
    return tuple(parents)


def verify_parent(root: Path, parent: Parent) -> None:
    """Do not trust caller objects or a public label; re-read the actual source."""
    data = source_file(root, parent.span.source_path).read_bytes()
    if hashlib.sha256(data).hexdigest() != parent.span.source_hash:
        raise CorpusError("SOURCE_HASH_MISMATCH")
    actual = next(
        (
            p
            for p in parse_bytes(data, parent.span.source_path)
            if p.parent_chunk_id == parent.parent_chunk_id
        ),
        None,
    )
    if actual != parent:
        raise CorpusError("FORGED_PARENT")
