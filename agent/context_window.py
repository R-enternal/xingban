"""What of the conversation reaches the model: a budget per stage, the newest turns first, relevant older turns next.

Tokens are estimated without a tokenizer (one unit per CJK character, one per Latin word, one per other character).
The estimate is recalibrated from the usage the provider reports, so a provider that counts differently is not
over- or under-packed for long.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math
import re
import threading

_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]")
_WORD = re.compile(r"[A-Za-z0-9]+")
_WORD_TOKENS = 1.3
_ENTRY_OVERHEAD = 8
_MIN_MESSAGE_TOKENS = 120
TRUNCATED = "…（内容较长，已截断）"


def raw_units(text: str) -> int:
    """The tokenizer-free count a budget is computed from."""
    words = _WORD.findall(text)
    cjk = len(_CJK.findall(text))
    return cjk + round(len(words) * _WORD_TOKENS) + len(text) - cjk - sum(len(word) for word in words)


class Estimator:
    """Units to tokens. The ratio moves slowly toward what the provider reports and never leaves a safe band."""

    def __init__(self, ratio: float = 1.0, *, floor: float = 0.6, ceiling: float = 3.0) -> None:
        self._ratio = ratio
        self._floor = floor
        self._ceiling = ceiling
        self._lock = threading.Lock()

    @property
    def ratio(self) -> float:
        return self._ratio

    def tokens(self, text: str) -> int:
        return max(1, math.ceil(raw_units(text) * self._ratio - 1e-9))

    def observe(self, units: int, reported_tokens: int) -> None:
        """Fold in one measurement: `units` of text were sent and the provider counted `reported_tokens`."""
        if units <= 0 or reported_tokens <= 0:
            return
        with self._lock:
            self._ratio = min(self._ceiling, max(self._floor, 0.8 * self._ratio + 0.2 * reported_tokens / units))


TOKENS = Estimator()


@dataclass(frozen=True)
class Budget:
    """Input a stage may use: the model's window, less its own output and what the tool loop may still add."""

    window: int
    output: int = 256
    tool_units: int = 0
    margin: float = 0.1

    @property
    def tokens(self) -> int:
        spare = int(self.window * (1 - self.margin)) - self.output
        return max(0, spare - math.ceil(self.tool_units * TOKENS.ratio))


@dataclass(frozen=True)
class Packed:
    history: tuple[dict[str, str], ...]
    stats: dict[str, int]

    def __bool__(self) -> bool:
        return bool(self.history)


def _terms(text: str) -> set[str]:
    """What a message is about: Latin words and CJK bigrams, enough to notice when an older turn is on the same subject."""
    words = {word.lower() for word in _WORD.findall(text) if len(word) >= 2}
    cjk = "".join(_CJK.findall(text))
    return words | {cjk[index:index + 2] for index in range(len(cjk) - 1)}


def pack_history(
    history: Sequence[Mapping[str, str]], *, message: str, budget_tokens: int, max_entries: int
) -> Packed:
    """Choose the history a stage receives: the newest entries up to `max_entries` that fit, then older entries on the
    subject of `message`. One entry never takes more than a third of the budget; what is cut is marked."""
    stats = {"entries": len(history), "kept": 0, "relevant": 0, "dropped": len(history), "truncated": 0, "chars": 0,
             "budget": budget_tokens, "used": 0}
    indexed = [(index, entry) for index, entry in enumerate(history)]
    if not indexed or budget_tokens <= 0:
        return Packed((), stats)
    cap = int(max(_MIN_MESSAGE_TOKENS, budget_tokens // 3) / TOKENS.ratio)
    texts: dict[int, str] = {}

    def text_of(index: int, entry: Mapping[str, str]) -> str:
        if index not in texts:
            content = entry["content"]
            texts[index] = content if len(content) <= cap else content[:cap] + TRUNCATED
        return texts[index]

    def cost(index: int, entry: Mapping[str, str]) -> int:
        return TOKENS.tokens(text_of(index, entry)) + _ENTRY_OVERHEAD

    window = indexed[-max_entries:]
    kept: list[tuple[int, Mapping[str, str]]] = []
    used = 0
    for index, entry in reversed(window):
        price = cost(index, entry)
        if kept and used + price > budget_tokens:
            break
        kept.append((index, entry))
        used += price
    kept.reverse()
    relevant: list[tuple[int, Mapping[str, str]]] = []
    if kept:
        about = _terms(message)
        for index, entry in indexed[:-len(window)]:
            if len(about & _terms(entry["content"])) < 2:
                continue
            price = cost(index, entry)
            if used + price > budget_tokens:
                break
            relevant.append((index, entry))
            used += price
    chosen = sorted(relevant + kept)
    sent = [text_of(index, entry) for index, entry in chosen]
    stats.update(
        kept=len(kept), relevant=len(relevant), dropped=len(history) - len(kept) - len(relevant), used=used,
        chars=sum(map(len, sent)), truncated=sum(text.endswith(TRUNCATED) for text in sent),
    )
    return Packed(tuple({"role": entry["role"], "content": text} for (_, entry), text in zip(chosen, sent)), stats)
