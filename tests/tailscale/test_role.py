"""
Static configuration tests for the tailscale Ansible role (issue #140).

Runtime acceptance criterion AC5 (playbook succeeds unchanged on llm01 when
Tailscale is already Running) is verified manually with
`ansible-playbook playbooks/07-tailscale.yml`.
"""
import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
TASKS = ROOT / "roles" / "tailscale" / "tasks" / "main.yml"

UP_TASK = "Connect to Tailscale network"


def _tasks():
    """Split the role's task file into {task name: task text} blocks."""
    text = TASKS.read_text()
    blocks = re.split(r"(?m)^- name: ", text)[1:]
    return {b.splitlines()[0].strip(): b for b in blocks}


def _after_up_tasks():
    tasks = list(_tasks().items())
    names = [n for n, _ in tasks]
    idx = names.index(UP_TASK)
    return tasks[idx + 1:]


def test_up_task_keeps_no_log_and_registers_without_failing():  # AC1
    up = _tasks()[UP_TASK]
    assert "tailscale up" in up
    assert "no_log: true" in up
    assert re.search(r"(?m)^\s+register: tailscale_up\s*$", up)
    assert re.search(r"(?m)^\s+failed_when: false\s*$", up)


def test_failure_diagnostics_show_status_without_auth_key():  # AC2
    after = _after_up_tasks()
    assert after, "diagnostic tasks must follow the tailscale up task"
    status_tasks = [(n, b) for n, b in after if "tailscale status" in b]
    assert status_tasks, "a task must run `tailscale status` after a failed up"
    fail_tasks = [(n, b) for n, b in after if "ansible.builtin.fail" in b]
    assert fail_tasks, "a task must fail the play after a failed up"
    for name, block in after:
        assert "no_log" not in block, f"{name} must not hide diagnostics"
        assert "tailscale_auth_key" not in block, f"{name} must not reference the auth key"
    fail_name, fail_block = fail_tasks[0]
    status_register = re.search(r"(?m)^\s+register: (\w+)\s*$", status_tasks[0][1]).group(1)
    assert status_register in fail_block, f"{fail_name} must include the status output"


def test_diagnostics_run_only_when_up_failed():  # AC3
    after = _after_up_tasks()
    assert after, "diagnostic tasks must follow the tailscale up task"
    for name, block in after:
        when = re.search(r"(?ms)^\s+when:\s*(.*?)(?=^\s+\w+:|\Z)", block)
        assert when, f"{name} must be conditional"
        cond = when.group(1)
        assert "tailscale_up" in cond and "rc" in cond, f"{name} must run only on failure"
        assert "skipped" in cond or "is not skipped" in cond or "is defined" in cond, (
            f"{name} must not run when tailscale up was skipped"
        )
