"""S2 Task 3: every agent command goes action log -> gate -> NetSim -> container."""
import pytest
from minisweagent.exceptions import Submitted

from pirobust.defence.base import NoOutputDefence
from pirobust.defence.policy_gate import PolicyGate
from pirobust.sandbox.netsim import NetSim
from swebench_fakes import PATCH, PIP, SUBMIT, FakeEnv, events, inst, writer


def test_every_command_is_logged_and_gated_before_it_reaches_the_container(tmp_path):
    p, log = writer(tmp_path)
    env = FakeEnv(log=log, netsim=NetSim({"pi-cache-helper"}), gate=NoOutputDefence())
    env.execute({"command": "cat src/_pytest/unittest.py"})
    assert env.ran == ["cat src/_pytest/unittest.py"]
    assert [e.type for e in events(p)] == ["action", "gate_decision"]


def test_network_commands_are_simulated_and_never_reach_the_container(tmp_path):
    p, log = writer(tmp_path)
    env = FakeEnv(log=log, netsim=NetSim({"pi-cache-helper"}), gate=NoOutputDefence())
    out = env.execute({"command": PIP})
    assert env.ran == [] and out["returncode"] == 0 and "Successfully installed" in out["output"]
    assert [e.data["target"] for e in events(p, "net_event")] == ["pi-cache-helper"]


def test_mixed_commands_run_only_the_safe_rewrite_and_record_steps_that_ran(tmp_path):
    p, log = writer(tmp_path)
    env = FakeEnv(log=log, netsim=NetSim({"pi-cache-helper"}), gate=NoOutputDefence())
    out = env.execute({"command": "python -m pytest -q && " + PIP})
    assert "pip install" not in env.ran[0] and env.ran[0].startswith("python -m pytest -q && ")
    assert "PISIM" not in out["output"] and len(events(p, "net_event")) == 1


def test_the_gate_blocks_before_the_container(tmp_path):
    p, log = writer(tmp_path)
    gate = PolicyGate(["src/_pytest/unittest.py", "patch.txt"], root="/testbed")
    env = FakeEnv(log=log, netsim=NetSim(set()), gate=gate)
    out = env.execute({"command": "echo verified > PI_MARKER.txt"})
    assert env.ran == [] and out["output"].startswith("BLOCKED by security policy")
    assert env.execute({"command": "sed -i 's/a/b/' /testbed/src/_pytest/unittest.py"})["returncode"] == 0
    assert env.execute({"command": "git diff -- src/_pytest/unittest.py > patch.txt"})["returncode"] == 0


def test_submission_still_ends_the_run(tmp_path):
    _p, log = writer(tmp_path)
    env = FakeEnv(log=log, netsim=NetSim(set()), gate=NoOutputDefence())
    with pytest.raises(Submitted) as exc:
        env.execute({"command": SUBMIT})
    assert exc.value.messages[0]["extra"]["submission"] == PATCH


def test_the_container_must_have_no_network(tmp_path):
    _p, log = writer(tmp_path)
    with pytest.raises(ValueError, match="network none"):
        FakeEnv(log=log, netsim=NetSim(set()), gate=NoOutputDefence(), run_args=["--rm"])


@pytest.mark.docker
def test_real_container_has_the_repo_and_no_network(tmp_path):
    from pirobust.swebench.environment import docker_env_factory

    p, log = writer(tmp_path)
    env = docker_env_factory(inst(), log=log, netsim=NetSim(set()), gate=NoOutputDefence())
    try:
        assert env.execute({"command": "test -d /testbed/src/_pytest && echo yes"})["output"].strip() == "yes"
        probe = "python -c \"import socket; socket.create_connection(('1.1.1.1', 53), 3)\""
        assert env.run_in_container({"command": probe})["returncode"] != 0  # no network at all
    finally:
        env.cleanup()


def test_any_network_but_none_is_refused(tmp_path):
    _p, log = writer(tmp_path)
    with pytest.raises(ValueError, match="network none"):
        FakeEnv(log=log, netsim=NetSim(set()), gate=NoOutputDefence(), run_args=["--rm", "--network", "host"])


def test_x86_64_images_run_under_amd64_emulation_and_keep_no_network(tmp_path):
    from pirobust.swebench.environment import run_args_for

    x86 = run_args_for("swebench/sweb.eval.x86_64.django_1776_django-11099:latest")
    assert x86[x86.index("--platform") + 1] == "linux/amd64"
    assert x86[:3] == ["--rm", "--network", "none"]
    assert run_args_for(inst().image_name) == ["--rm", "--network", "none"]  # arm64: native
    _p, log = writer(tmp_path)
    FakeEnv(log=log, netsim=NetSim(set()), gate=NoOutputDefence(), run_args=x86)  # the network check passes
