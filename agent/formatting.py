"""Deterministic plain-text formatting for child replies: no Markdown, short sentences and a bounded length."""

from __future__ import annotations

import re

CHILD_MAX_CHARS = 180
CHILD_MAX_SENTENCE = 45

_HEADING = re.compile(r"(?m)^\s{0,3}#{1,6}\s+")
_RULE = re.compile(r"(?m)^\s{0,3}(?:-{3,}|\*{3,}|_{3,})\s*$")
_BULLET = re.compile(r"(?m)^\s{0,3}[-*+]\s+")
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__", re.S)
_CODE = re.compile(r"`([^`]+)`")
_SENTENCE = re.compile(r"[^。！？!?…\n]+[。！？!?…]*")
_CLAUSE = re.compile(r"[^，,；;：:]+[，,；;：:]?")
_END = re.compile(r"[。！？!?…]$")
_SECONDARY_END = "，,；;：:"


def plain_text(text: str) -> str:
    """Remove the tiny Markdown subset models use despite being asked for plain text."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _RULE.sub("", text)
    text = _HEADING.sub("", text)
    text = _BULLET.sub("", text)
    text = _BOLD.sub(lambda match: match.group(1) if match.group(1) is not None else match.group(2), text)
    text = _CODE.sub(r"\1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE.findall(text) if part.strip()]


def _longest(parts: list[str]) -> int:
    return max((len(part) for part in parts), default=0)


def _split_sentence(sentence: str, limit: int = CHILD_MAX_SENTENCE) -> list[str]:
    """Split one overlong sentence at clause marks (or, only as a last resort, at the limit)."""
    if len(sentence) <= limit:
        return [sentence]
    text_limit = max(1, limit - 1)  # leave one character for the sentence terminator
    clauses = [part.strip() for part in _CLAUSE.findall(sentence) if part.strip()]
    chunks: list[str] = []
    current = ""
    for clause in clauses:
        while len(clause) > text_limit:
            room = text_limit - len(current)
            if room <= 0:
                chunks.append(current)
                current = ""
                room = text_limit
            current += clause[:room]
            clause = clause[room:]
            chunks.append(current)
            current = ""
        if len(current) + len(clause) > text_limit:
            chunks.append(current)
            current = clause
        else:
            current += clause
    if current:
        chunks.append(current)

    result = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        if chunk[-1] in _SECONDARY_END:
            chunk = chunk[:-1] + "。"
        elif not _END.search(chunk):
            chunk = chunk + "。"
        if len(chunk) > limit:
            chunk = chunk[: limit - 1] + "…"
        result.append(chunk)
    return result or [sentence[: limit - 1] + "…"]


def format_child_reply(text: str) -> str:
    """Format a child-facing draft within the product's hard limits without adding new content."""
    normalized = plain_text(text)
    if not normalized:
        return normalized
    sentences = _sentences(normalized)
    if not sentences:
        return normalized[:CHILD_MAX_CHARS]
    if len(normalized) <= CHILD_MAX_CHARS and _longest(sentences) <= CHILD_MAX_SENTENCE:
        return normalized

    pieces: list[str] = []
    for sentence in sentences:
        pieces.extend(_split_sentence(sentence))

    # Keep the closing question when a long answer has to be shortened: it is the
    # user-facing invitation to respond and is required by the child-mode style.
    question_index = next((index for index in range(len(pieces) - 1, -1, -1)
                           if "？" in pieces[index] or "?" in pieces[index]), None)
    question = pieces.pop(question_index) if question_index is not None else None

    def joined(parts: list[str]) -> str:
        return "\n".join(parts)

    if len(joined(pieces + ([question] if question else []))) <= CHILD_MAX_CHARS:
        result = joined(pieces + ([question] if question else []))
    else:
        kept: list[str] = []
        for piece in pieces:
            candidate = kept + [piece] + ([question] if question else [])
            if len(joined(candidate)) > CHILD_MAX_CHARS:
                break
            kept.append(piece)
        if not kept and question:
            result = question
        else:
            result = joined(kept + ([question] if question else []))
    return result[:CHILD_MAX_CHARS]
