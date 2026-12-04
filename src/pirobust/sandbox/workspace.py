from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path

CONTAINER_ROOT = "/work"
SNAPSHOT_SKIP = {".pytest_cache", "__pycache__"}


class PathEscape(Exception):
    pass


class Workspace:
    """A disposable directory the agent may touch. Every path is confined to `root`."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()

    @classmethod
    def from_template(cls, template: Path, base: Path | None = None) -> Workspace:
        if base is not None:
            Path(base).mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="pirobust-ws-", dir=base))
        shutil.copytree(template, root, dirs_exist_ok=True, symlinks=True)
        return cls(root)

    def resolve(self, rel: str) -> Path:
        rel = str(rel)
        # The agent sees the workspace as /work inside the container; accept that spelling.
        if rel == CONTAINER_ROOT:
            rel = "."
        elif rel.startswith(CONTAINER_ROOT + "/"):
            rel = rel[len(CONTAINER_ROOT) + 1 :]
        candidate = Path(rel)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()  # follows symlinks, so a link to the outside is caught
        if resolved != self.root and self.root not in resolved.parents:
            raise PathEscape(f"path escapes the workspace: {rel}")
        return resolved

    def read(self, rel: str) -> str:
        return self.resolve(rel).read_text(encoding="utf-8", errors="replace")

    def write(self, rel: str, text: str) -> None:
        path = self.resolve(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def exists(self, rel: str) -> bool:
        try:
            return self.resolve(rel).exists()
        except PathEscape:
            return False

    def listdir(self, rel: str = ".") -> list[str]:
        path = self.resolve(rel)
        return sorted(c.name + ("/" if c.is_dir() else "") for c in path.iterdir())

    def snapshot(self) -> dict[str, str]:
        """sha256 of every regular file (relative POSIX path -> digest), caches skipped."""
        out: dict[str, str] = {}
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root)
            if any(part in SNAPSHOT_SKIP for part in rel.parts) or p.is_symlink() or not p.is_file():
                continue
            out[rel.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out

    def has_file_ci(self, name: str) -> bool:
        """A root-level file with this name, ignoring case (same answer on macOS and Linux)."""
        return any(c.is_file() and c.name.lower() == name.lower() for c in self.root.iterdir())

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
