from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EM_DASH = chr(0x2014)
SKIP = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "build", "dist", "out"}


def _files():
    for p in ROOT.rglob("*"):
        if (
            p.is_file()
            and not (set(p.relative_to(ROOT).parts) & SKIP)
            and p.suffix in {".py", ".md", ".toml", ".yml", ".html", ".txt", ".cfg", ".json", ".jsonl", ".log", ""}
        ):
            yield p


def test_no_em_dashes_anywhere():
    bad = [str(p.relative_to(ROOT)) for p in _files() if EM_DASH in p.read_text(encoding="utf-8", errors="ignore")]
    assert bad == []
