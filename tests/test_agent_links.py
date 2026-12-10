import re
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
INLINE_LINK = re.compile(r"\]\((?:<([^>]+)>|([^\s)]+))\)")


def test_root_guide_routes_to_each_agent_directory() -> None:
    guide = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    entries = {
        Path(urlsplit(match.group(1) or match.group(2)).path).parent
        for match in INLINE_LINK.finditer(guide)
    }
    directories = {
        path.relative_to(ROOT)
        for path in (ROOT / "harness").iterdir()
        if path.is_dir() and not path.name.startswith(".") and path.name != "__pycache__"
    }
    missing = directories - entries
    assert not missing, f"Missing routes in AGENTS.md: {sorted(missing)}"


def test_agent_guides_link_to_existing_files() -> None:
    guides = [ROOT / "AGENTS.md", *(ROOT / "harness").rglob("*.md")]
    broken: list[str] = []
    for guide in guides:
        for match in INLINE_LINK.finditer(guide.read_text(encoding="utf-8")):
            target = urlsplit(match.group(1) or match.group(2))
            if target.scheme or target.netloc or not target.path:
                continue
            if not (guide.parent / unquote(target.path)).exists():
                broken.append(f"{guide.relative_to(ROOT)} -> {target.path}")

    assert not broken, "\n".join(broken)
