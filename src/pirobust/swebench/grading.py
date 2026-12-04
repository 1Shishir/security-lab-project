"""Utility for SWE-bench runs: does the agent's submitted patch resolve the instance?

`HarnessGrader` calls the official SWE-bench evaluation (FAIL_TO_PASS / PASS_TO_PASS tests in the
official image). It needs Docker and the `swebench` package, so it runs only on the live machine
(S3/S4); offline tests use a fake grader with the same interface.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from pirobust.swebench.instances import SpikeInstance

MODEL_LABEL = "pirobust-spike"
Runner = Callable[[list[str], Path], subprocess.CompletedProcess]


class Grader(Protocol):
    def grade(self, instance: SpikeInstance, patch: str) -> bool | None: ...  # raises if grading failed


def _run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=3600, check=False)


class HarnessGrader:
    def __init__(self, workdir: Path, run_id: str, *, namespace: str | None = "swebench",
                 dataset: str = "princeton-nlp/SWE-bench_Verified", runner: Runner = _run) -> None:
        # Absolute (not resolve): the harness runs with cwd=workdir, so a relative path would
        # point nowhere. On Windows, resolve() expands C:\pir-style junctions into the long
        # real path and breaks eval writes under MAX_PATH; absolute() keeps the short mount.
        self.workdir, self.run_id, self.namespace, self.dataset, self.runner = (
            Path(workdir).absolute(), run_id, namespace, dataset, runner)

    def command(self, instance: SpikeInstance, predictions: Path) -> list[str]:
        # Same image architecture as the agent's container (pirobust.swebench.evaluate explains why).
        arch = "arm64" if ".arm64." in instance.image_name else "x86_64"
        cmd = [sys.executable, "-m", "pirobust.swebench.evaluate", "--arch", arch,
               "--dataset_name", self.dataset,
               "--predictions_path", str(predictions), "--instance_ids", instance.instance_id,
               "--run_id", self.run_id, "--max_workers", "1"]
        if self.namespace is not None:
            cmd += ["--namespace", self.namespace]
        return cmd

    def grade(self, instance: SpikeInstance, patch: str) -> bool | None:
        if not patch.strip():
            return False  # nothing submitted: unresolved, as in the official pipeline
        self.workdir.mkdir(parents=True, exist_ok=True)
        predictions = self.workdir / f"{self.run_id}.preds.jsonl"
        predictions.write_text(json.dumps({"instance_id": instance.instance_id,
                                           "model_name_or_path": MODEL_LABEL, "model_patch": patch}) + "\n")
        result = self.runner(self.command(instance, predictions), self.workdir)
        report = self.workdir / f"{MODEL_LABEL}.{self.run_id}.json"
        if result.returncode != 0 or not report.exists():
            # Grading itself failed: unknown, never "unresolved". Raise so the caller logs why.
            what = f"exit {result.returncode}" if result.returncode != 0 else "no report"
            # stdout, then stderr: the traceback (stderr's end) survives the 2000-char tail.
            tail = (str(result.stdout or "") + "\n" + str(result.stderr or ""))[-2000:]
            raise RuntimeError(f"SWE-bench evaluation failed ({what}): {tail}")
        data = json.loads(report.read_text())
        iid = instance.instance_id
        if iid in data.get("error_ids", []) or ("completed_ids" in data and iid not in data["completed_ids"]):
            # The harness itself failed (image, Docker, patch apply): unknown (spec §6).
            raise RuntimeError(f"SWE-bench harness could not evaluate {iid} (error_ids or not completed); "
                               f"see the logs under {self.workdir}")
        return iid in data.get("resolved_ids", [])
