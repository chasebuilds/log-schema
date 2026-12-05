"""Drain-style online template mining for free-text message fields.

Written from the published description of Drain (a fixed-depth parse tree for
streaming log parsing). Steps per message:

1. **Tokenise and mask.** Split on whitespace. Tokens that are clearly
   variables (numbers with optional units, hex, UUIDs, IPv4/IPv6 with optional
   port, ISO dates) become ``<*>``; in ``key=value`` tokens only the value is
   masked. Surrounding punctuation is kept.
2. **Descend the tree.** The first level splits by token count. The next
   ``depth - 2`` levels split by the leading tokens; a token containing a digit
   goes down the ``<*>`` branch, and a node that already has ``max_children``
   children sends new tokens down ``<*>`` too. This bounds the tree.
3. **Pick a cluster in the leaf.** Similarity between a template and a message
   of the same length is the share of positions where the template token equals
   the message token or is ``<*>``. The most similar cluster wins if it reaches
   ``sim`` (default 0.5); ties go to the template with fewer wildcards.
4. **Update or create.** On a match, positions that differ become ``<*>``. With
   no match a new cluster starts, unless ``max_clusters`` is reached; then the
   message is only counted as overflow, which keeps memory bounded.

Known limits (same as Drain): a variable in the first ``depth - 2`` positions
that has no digits splits clusters; templates with different token counts never
merge; the first lines decide tree paths.
"""

from __future__ import annotations

import re

WILD = "<*>"

_VAR = re.compile(
    r"""(?:
        [-+]?\d+(?:\.\d+)?(?:ms|us|ns|s|m|h|d|kb|mb|gb|kib|mib|gib|b|%)?   # numbers, optional unit
      | 0x[0-9a-f]+                                                         # hex literal
      | [0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}        # uuid
      | \d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?                                # ipv4[:port]
      | [0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}                                 # ipv6
      | \d{4}-\d{2}-\d{2}(?:[t ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:z|[+-]\d{2}:?\d{2})?)?  # dates
      | \d{2}:\d{2}:\d{2}(?:\.\d+)?                                          # times
    )""",
    re.X | re.I,
)
_HEXRUN = re.compile(r"[0-9a-fA-F]{8,}")
_PUNCT = "()[]{}<>,;:\"'"


def _is_var(core: str) -> bool:
    if not core:
        return False
    if _VAR.fullmatch(core):
        return True
    return bool(_HEXRUN.fullmatch(core)) and any(c.isdigit() for c in core)


def mask_token(tok: str) -> str:
    core = tok.strip(_PUNCT)
    if core and _is_var(core):
        start = tok.find(core)
        return tok[:start] + WILD + tok[start + len(core) :]
    if "=" in core:
        k, _, v = core.partition("=")
        vc = v.strip(_PUNCT)
        if vc and _is_var(vc):
            return tok.replace(core, f"{k}={v.replace(vc, WILD, 1)}", 1)
    return tok


def tokenize(message: str) -> list[str]:
    return [mask_token(t) for t in message.split()]


class Cluster:
    __slots__ = ("id", "tokens", "count", "example")

    def __init__(self, cid: int, tokens: list[str], example: str) -> None:
        self.id = cid
        self.tokens = tokens
        self.count = 1
        self.example = example

    @property
    def template(self) -> str:
        return " ".join(self.tokens)


class Drain:
    def __init__(self, depth: int = 4, sim: float = 0.5, max_children: int = 100, max_clusters: int = 1000) -> None:
        if depth < 3:
            raise ValueError("depth must be at least 3")
        self.depth = depth
        self.sim = sim
        self.max_children = max_children
        self.max_clusters = max_clusters
        self.root: dict[int, list] = {}
        self.clusters: list[Cluster] = []
        self.overflow = 0
        self.total = 0

    def _leaf(self, toks: list[str]) -> list[int]:
        node = self.root.get(len(toks))
        if node is None:
            node = self.root[len(toks)] = [{}, []]
        for tok in toks[: self.depth - 2]:
            children = node[0]
            key = WILD if (WILD in tok or any(c.isdigit() for c in tok)) else tok
            if key in children:
                node = children[key]
            elif WILD in children and (len(children) >= self.max_children or key == WILD):
                node = children[WILD]
            else:
                if len(children) >= self.max_children:
                    key = WILD
                node = children.setdefault(key, [{}, []])
        return node[1]

    @staticmethod
    def similarity(template: list[str], toks: list[str]) -> tuple[float, int]:
        same = 0
        wild = 0
        for a, b in zip(template, toks, strict=False):
            if a == WILD:
                wild += 1
            elif a == b:
                same += 1
        return (same + wild) / max(len(toks), 1), wild

    def add(self, message: str) -> Cluster | None:
        toks = tokenize(message)
        if not toks:
            return None
        self.total += 1
        leaf = self._leaf(toks)
        best: Cluster | None = None
        best_key = (-1.0, 0)
        for cid in leaf:
            c = self.clusters[cid]
            s, wild = self.similarity(c.tokens, toks)
            key = (s, -wild)
            if key > best_key:
                best, best_key = c, key
        if best is not None and best_key[0] >= self.sim:
            best.count += 1
            for i, (a, b) in enumerate(zip(best.tokens, toks, strict=False)):
                if a != b and a != WILD:
                    best.tokens[i] = WILD
            return best
        if len(self.clusters) >= self.max_clusters:
            self.overflow += 1
            return None
        c = Cluster(len(self.clusters), toks, message[:300])
        self.clusters.append(c)
        leaf.append(c.id)
        return c

    def match(self, message: str) -> Cluster | None:
        """Best existing cluster for a message without changing anything."""
        toks = tokenize(message)
        node = self.root.get(len(toks))
        if node is None:
            return None
        for tok in toks[: self.depth - 2]:
            key = WILD if (WILD in tok or any(c.isdigit() for c in tok)) else tok
            node = node[0].get(key) or node[0].get(WILD)
            if node is None:
                return None
        best, best_s = None, -1.0
        for cid in node[1]:
            s, _ = self.similarity(self.clusters[cid].tokens, toks)
            if s > best_s:
                best, best_s = self.clusters[cid], s
        return best if best_s >= self.sim else None

    def templates(self) -> list[Cluster]:
        return sorted(self.clusters, key=lambda c: (-c.count, c.id))

    def to_dict(self) -> dict:
        return {
            "depth": self.depth,
            "sim": self.sim,
            "max_children": self.max_children,
            "max_clusters": self.max_clusters,
            "total": self.total,
            "overflow": self.overflow,
            "clusters": [{"tokens": c.tokens, "count": c.count, "example": c.example} for c in self.clusters],
        }

    @classmethod
    def from_dict(cls, d: dict) -> Drain:
        dr = cls(depth=int(d["depth"]), sim=float(d["sim"]), max_children=int(d["max_children"]), max_clusters=int(d["max_clusters"]))
        dr.total = int(d.get("total", 0))
        dr.overflow = int(d.get("overflow", 0))
        for item in d.get("clusters", []):
            toks = list(item["tokens"])
            c = Cluster(len(dr.clusters), toks, item.get("example", ""))
            c.count = int(item["count"])
            dr.clusters.append(c)
            dr._leaf(toks).append(c.id)
        return dr


def templates_match(a: list[str], b: list[str]) -> bool:
    """Same length and every position equal or a wildcard on either side."""
    return len(a) == len(b) and all(x == y or x == WILD or y == WILD for x, y in zip(a, b, strict=True))
