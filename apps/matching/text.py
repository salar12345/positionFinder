"""Offline text similarity: TF-IDF vectors and cosine, in pure Python."""

from __future__ import annotations

import math
import re
from collections import Counter

_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#.]*[a-z0-9+#]|[a-z0-9]")
STOPWORDS = frozenset(
    """a about above after all also am an and any are as at be because been being both but by
    can could did do does doing for from further had has have having he her here hers him his how
    i if in into is it its just me more most my no nor not of off on once only or other our ours
    out over own same she should so some such than that the their theirs them then there these they
    this those through to too under until up very was we were what when where which while who whom
    why will with would you your yours etc e.g i.e via per within across using use used work
    working job role team company we're you'll you're join looking opportunity""".split()
)


def tokenize(text: str) -> list[str]:
    tokens = []
    for tok in _TOKEN.findall(text.lower()):
        if tok in STOPWORDS or tok.isdigit():
            continue
        if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss") and tok.isalpha():
            tok = tok[:-1]  # cheap plural folding: services → service
        tokens.append(tok)
    return tokens


def _weights(counts: Counter, idf: dict[str, float], default_idf: float) -> dict[str, float]:
    vec = {t: (1 + math.log(c)) * idf.get(t, default_idf) for t, c in counts.items()}
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {t: v / norm for t, v in vec.items()}


class TfidfScorer:
    """IDF is learned from the documents being ranked, so common words in job ads
    ("experience", "engineer") weigh little and specific ones ("kubernetes") weigh a lot."""

    def __init__(self, docs: list[str]):
        self._counts = [Counter(tokenize(d)) for d in docs]
        n = len(self._counts)
        df: Counter = Counter()
        for c in self._counts:
            df.update(c.keys())
        self._idf = {t: math.log((1 + n) / (1 + d)) + 1 for t, d in df.items()}
        self._default_idf = math.log(1 + n) + 1  # word no job uses
        self._vectors = [_weights(c, self._idf, self._default_idf) for c in self._counts]

    def similarities(self, query: str) -> list[float]:
        """Cosine similarity of `query` with every document, in document order."""
        q = _weights(Counter(tokenize(query)), self._idf, self._default_idf)
        if not q:
            return [0.0] * len(self._vectors)
        return [sum(w * vec.get(t, 0.0) for t, w in q.items()) for vec in self._vectors]
