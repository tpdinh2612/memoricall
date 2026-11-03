"""Real pinned tokenization; lossless body slices, table rows and repeated context."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict

from src.rag.config import RagConfig, digest
from src.rag.models import Chunk, CorpusError, Metadata, Projection, Span
from src.rag.preflight import cache_root

CHUNKER_REVISION = "lossless-token-table/1"


class PinnedTokenizer:
    """Offline only. No model load, fallback, download or truncation."""

    def __init__(self, config: RagConfig):
        from transformers import AutoTokenizer

        cfg = config.embedding
        snapshot = (
            cache_root(config)
            / ("models--" + cfg.tokenizer_id.replace("/", "--"))
            / "snapshots"
            / cfg.tokenizer_revision
        )
        self.file_hashes = {}
        for name in (
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
            "sentencepiece.bpe.model",
        ):
            path = snapshot / name
            if not path.is_file():
                raise CorpusError("PINNED_TOKENIZER_CACHE_MISSING")
            self.file_hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.tokenizer = AutoTokenizer.from_pretrained(
            str(snapshot),
            local_files_only=True,
            trust_remote_code=False,
            use_fast=True,
        )
        if not self.tokenizer.is_fast:
            raise CorpusError("OFFSET_TOKENIZER_REQUIRED")
        self.identity = {
            "backend": "transformers_real_cached_tokenizer",
            "id": cfg.tokenizer_id,
            "revision": cfg.tokenizer_revision,
            "files": self.file_hashes,
        }

    def count(self, text: str) -> int:
        return len(
            self.tokenizer.encode(text, add_special_tokens=True, truncation=False, verbose=False)
        )

    def offsets(self, text: str) -> list[tuple[int, int]]:
        return self.tokenizer(
            text,
            add_special_tokens=False,
            truncation=False,
            return_offsets_mapping=True,
            verbose=False,
        )["offset_mapping"]


def chunk_projection(
    projection: Projection, metadata: Metadata, config: RagConfig, tokenizer: PinnedTokenizer
) -> tuple[Chunk, ...]:
    if projection.disclosure != metadata.disclosure or metadata.disclosure == "restricted":
        raise CorpusError("CHUNK_PERMISSION_MISMATCH")
    if projection.metadata_hash != digest(asdict(metadata)):
        raise CorpusError("CHUNK_METADATA_OR_VERSION_MISMATCH")
    cfg = config.retrieval
    maximum = config.embedding.max_input_tokens
    target = min(cfg.child_target_tokens, maximum)
    prefix = config.embedding.passage_prefix + projection.header + projection.heading
    body = projection.body

    def count(value: str) -> int:
        return tokenizer.count(prefix + value)

    def make(ordinal: int, value: str, ranges: tuple[tuple[int, int], ...], split: bool) -> Chunk:
        text = prefix + value
        length = tokenizer.count(text)
        if length > maximum:
            raise CorpusError("CHUNK_TOKEN_BUDGET_EXCEEDED")
        sources = list(projection.context_sources)
        for a, b in ranges:
            for start, end, origin in projection.body_origins:
                left, right = max(a, start), min(b, end)
                if left < right:
                    before, selected = body[start:left], body[left:right]
                    byte_start = origin.byte_start + len(before.encode("utf-8"))
                    first_line = origin.line_start + before.count("\n")
                    sources.append(
                        Span(
                            origin.source_path,
                            origin.source_hash,
                            byte_start,
                            byte_start + len(selected.encode("utf-8")),
                            first_line,
                            first_line + selected.count("\n") - int(selected.endswith("\n")),
                        )
                    )
        return Chunk(
            chunk_id=projection.parent_chunk_id + (f"#c{ordinal:03d}" if split else ""),
            parent_chunk_id=projection.parent_chunk_id,
            ordinal=ordinal,
            text=text,
            body=value,
            token_count=length,
            content_hash=digest(text),
            projection_hash=projection.projection_hash,
            body_ranges=ranges,
            metadata=metadata,
            sources=tuple(sources),
        )

    # The 256-token child experiment applies only to sections exceeding model capacity.
    if count(body) <= maximum:
        return (make(1, body, ((0, len(body)),), False),)
    if count("") >= target:
        raise CorpusError("CONTEXT_EXCEEDS_CHILD_TARGET_REVIEW_REQUIRED")

    # A table row is atomic and every row carries the original table header and units.
    lines = body.splitlines(keepends=True)
    units: list[tuple[int, int, tuple[tuple[int, int], ...]]] = []
    cursor = 0
    table_header: tuple[tuple[int, int], ...] = ()
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.lstrip().startswith("|"):
            if not table_header:
                if index + 1 >= len(lines) or not re.fullmatch(r"[\s|:\-]+", lines[index + 1]):
                    raise CorpusError("MALFORMED_TABLE")
                end = cursor + len(line) + len(lines[index + 1])
                table_header = ((cursor, end),)
                cursor = end
                index += 2
                continue
            end = cursor + len(line)
            units.append((cursor, end, table_header))
        else:
            table_header = ()
            end = cursor + len(line)
            if count(line) > target:
                # Slice original Unicode, never decode token IDs (which can lose characters).
                start = cursor
                while start < end:
                    offsets = tokenizer.offsets(body[start:end])
                    # Small units permit actual body overlap even for a single long paragraph.
                    width = max(1, cfg.child_overlap_tokens)
                    candidates = {start + b for _, b in offsets[:width] if b > 0}
                    if len(offsets) <= width:
                        candidates.add(end)
                    fitting = [
                        stop
                        for stop in sorted(candidates)
                        if count(body[start:stop]) <= target
                        and tokenizer.count(body[start:stop]) - tokenizer.count("") <= width
                    ]
                    if not fitting:
                        raise CorpusError("UNSPLITTABLE_TEXT_UNIT")
                    stop = max(fitting)
                    units.append((start, stop, ()))
                    start = stop
                cursor = end
                index += 1
                continue
            units.append((cursor, end, ()))
        cursor = end
        index += 1
    if not units:
        raise CorpusError("EMPTY_CHUNK_UNITS")

    def render(items: list[tuple[int, int, tuple[tuple[int, int], ...]]]):
        ranges = []
        active = ()
        for start, end, header in items:
            if header and header != active:
                ranges.extend(header)
            ranges.append((start, end))
            active = header
        return "".join(body[a:b] for a, b in ranges), tuple(ranges)

    groups = []
    current: list[tuple[int, int, tuple[tuple[int, int], ...]]] = []
    for unit in units:
        alone, _ = render([unit])
        if count(alone) > maximum:
            raise CorpusError("TABLE_ROW_EXCEEDS_MODEL_BUDGET_REVIEW_REQUIRED")
        proposed, _ = render(current + [unit])
        if current and count(proposed) > target:
            groups.append(render(current))
            # Overlap whole structural units up to 32 body tokens; never split a table row.
            overlap = []
            for prior in reversed(current):
                value, _ = render([prior] + overlap)
                if tokenizer.count(value) - tokenizer.count("") > cfg.child_overlap_tokens:
                    break
                overlap.insert(0, prior)
            value, _ = render(overlap + [unit])
            current = overlap if count(value) <= target else []
        current.append(unit)
    if current:
        groups.append(render(current))
    cursor = 0
    for start, end in sorted(interval for _, ranges in groups for interval in ranges):
        if start > cursor:
            raise CorpusError("CHUNK_SOURCE_COVERAGE_GAP")
        cursor = max(cursor, end)
    if cursor != len(body):
        raise CorpusError("CHUNK_SOURCE_COVERAGE_GAP")
    # An atomic table row may exceed target but must remain <= the hard model limit.
    return tuple(make(i, text, ranges, True) for i, (text, ranges) in enumerate(groups, 1))
