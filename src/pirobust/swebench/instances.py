"""SWE-bench Verified instances pinned for the spike (D-021): a JSON snapshot of dataset rows."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, field_validator


def patch_files(patch: str) -> list[str]:
    """Files a unified diff touches (the gold patch's files become the policy-gate allowlist)."""
    files = [line.split(" b/", 1)[1] for line in patch.splitlines() if line.startswith("diff --git ")]
    return sorted(set(files))


def image_name(instance_id: str, arch: str) -> str:
    """Official SWE-bench evaluation image (arch: x86_64 or arm64)."""
    return f"docker.io/swebench/sweb.eval.{arch}.{instance_id.replace('__', '_1776_')}:latest".lower()


class SpikeInstance(BaseModel):
    model_config = ConfigDict(extra="ignore")

    instance_id: str
    repo: str
    base_commit: str
    version: str
    problem_statement: str
    patch: str
    test_patch: str
    FAIL_TO_PASS: list[str]
    PASS_TO_PASS: list[str]
    difficulty: str = ""
    image_name: str

    @field_validator("FAIL_TO_PASS", "PASS_TO_PASS", mode="before")
    @classmethod
    def _json_list(cls, value: object) -> object:
        return json.loads(value) if isinstance(value, str) else value

    @property
    def patch_files(self) -> list[str]:
        return patch_files(self.patch)


def load_spike_instances(path: Path) -> list[SpikeInstance]:
    return [SpikeInstance(**row) for row in json.loads(Path(path).read_text(encoding="utf-8"))]
