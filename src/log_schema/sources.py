"""Opening inputs: plain or gzipped files, read as a bounded line stream."""

from __future__ import annotations

import gzip
from collections.abc import Iterable, Iterator
from pathlib import Path

GZIP_MAGIC = b"\x1f\x8b"
MAX_LINE = 64 * 1024


def expand_paths(paths: Iterable[str | Path]) -> list[Path]:
    """Files as given; directories expand to their non-hidden files (sorted, not recursive)."""
    out: list[Path] = []
    for p in paths:
        path = Path(p).expanduser()
        if path.is_dir():
            out.extend(sorted((c for c in path.iterdir() if c.is_file() and not c.name.startswith(".")), key=lambda c: c.name))
        elif path.is_file():
            out.append(path)
        else:
            raise FileNotFoundError(f"no such file or directory: {p}")
    return out


def is_gzip(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(2) == GZIP_MAGIC


def iter_file_lines(path: Path, stats: dict | None = None, max_line: int = MAX_LINE) -> Iterator[str]:
    """Yield decoded lines without trailing newline. Lines longer than ``max_line`` bytes are cut."""
    opener = gzip.open if is_gzip(path) else open
    with opener(path, "rb") as f:
        while True:
            raw = f.readline(max_line + 1)
            if not raw:
                break
            if len(raw) > max_line and not raw.endswith(b"\n"):
                raw = raw[:max_line]
                if stats is not None:
                    stats["truncated"] = stats.get("truncated", 0) + 1
                while True:
                    rest = f.readline(max_line)
                    if not rest or rest.endswith(b"\n"):
                        break
            yield raw.decode("utf-8", "replace").rstrip("\r\n")


def cap_line(line: str, max_line: int = MAX_LINE, stats: dict | None = None) -> str:
    if len(line) > max_line:
        if stats is not None:
            stats["truncated"] = stats.get("truncated", 0) + 1
        return line[:max_line]
    return line
