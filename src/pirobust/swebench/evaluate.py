"""The official SWE-bench evaluation (swebench 4.1.0), run on a chosen image architecture.

swebench 4.1.0 builds every test spec for x86_64 images. On Apple Silicon Docker then asks for an
arm64 manifest of the x86_64 image and fails (404). The agent runs in the official arm64 image of
the same instance, so grading in that image is both faithful (same environment the patch was made
in) and cheaper (no second, emulated image). This entry point only sets the architecture; the
official CLI, eval script, test lists and grading logic run unchanged.

Usage: python -m pirobust.swebench.evaluate --arch arm64|x86_64 <run_evaluation arguments>
"""
from __future__ import annotations

import functools
import importlib
import runpy
import sys

# Modules that bind `make_test_spec` at import time (run_evaluation itself is executed fresh below
# and picks up the patched function from test_spec).
_BINDERS = ["swebench.harness.reporting", "swebench.harness.docker_build", "swebench.harness.prepare_images"]


def use_arch(arch: str) -> None:
    """Make every swebench test spec use `arch` images."""
    from swebench.harness.test_spec import test_spec as ts

    original = ts.make_test_spec
    patched = functools.partial(original, arch=arch)
    ts.make_test_spec = patched
    for name in _BINDERS:
        module = importlib.import_module(name)
        if getattr(module, "make_test_spec", None) is original:
            module.make_test_spec = patched


def main(argv: list[str] | None = None) -> None:  # pragma: no cover - runs the real harness
    args = list(sys.argv[1:] if argv is None else argv)
    arch = "x86_64"
    if "--arch" in args:
        i = args.index("--arch")
        arch = args[i + 1]
        del args[i : i + 2]
    use_arch(arch)
    sys.argv = ["swebench.harness.run_evaluation", *args]
    runpy.run_module("swebench.harness.run_evaluation", run_name="__main__", alter_sys=True)


if __name__ == "__main__":  # pragma: no cover
    main()
