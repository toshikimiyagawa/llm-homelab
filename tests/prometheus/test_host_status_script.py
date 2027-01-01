"""
Behaviour tests for the llm-homelab host status textfile script (issue #146).

The script's inputs are overridable through environment variables so the
reboot / NVIDIA driver mismatch rules can be exercised without a real host.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "roles" / "prometheus" / "files" / "llm-homelab-host-status.sh"
PROM_FILE = "llm_homelab_host_status.prom"

PROC_TEMPLATE = (
    "NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  {version}  "
    "Release Build  (dvs-builder@example)  Tue Jun 23 08:17:01 UTC 2026\n"
    "GCC version:  gcc version 15.2.0\n"
)


def _run(tmp_path, *, reboot=False, loaded="580.196.11", module="580.196.11",
         userspace="580.196.11", proc_present=True):
    textfile_dir = tmp_path / "textfile"
    textfile_dir.mkdir(exist_ok=True)
    proc = tmp_path / "nvidia_version"
    if proc_present:
        proc.write_text(PROC_TEMPLATE.format(version=loaded))
    reboot_file = tmp_path / "reboot-required"
    if reboot:
        reboot_file.write_text("*** System restart required ***\n")
    libdir = tmp_path / "lib"
    libdir.mkdir(exist_ok=True)
    (libdir / "libnvidia-ml.so.1").write_text("")
    (libdir / f"libnvidia-ml.so.{userspace}").write_text("")
    env = {
        "PATH": "/usr/bin:/bin",
        "PROC_NVIDIA_VERSION": str(proc),
        "REBOOT_REQUIRED_FILE": str(reboot_file),
        "TEXTFILE_DIR": str(textfile_dir),
        "MODINFO_VERSION_CMD": f"echo {module}",
        "NVML_LIB_GLOB": str(libdir / "libnvidia-ml.so.*.*"),
    }
    result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return (textfile_dir / PROM_FILE).read_text()


def _value(output, metric):
    match = re.search(rf"^{metric}(\{{[^}}]*\}})? (\d+)$", output, re.MULTILINE)
    assert match, f"{metric} missing in:\n{output}"
    return int(match.group(2)), match.group(1) or ""


def test_reboot_required_reflects_file(tmp_path):
    with_file, without_file = tmp_path / "with", tmp_path / "without"
    with_file.mkdir()
    without_file.mkdir()
    assert _value(_run(with_file, reboot=True), "llm_homelab_reboot_required")[0] == 1
    assert _value(_run(without_file), "llm_homelab_reboot_required")[0] == 0


def test_mismatch_zero_when_all_versions_equal(tmp_path):
    value, labels = _value(_run(tmp_path), "llm_homelab_nvidia_driver_mismatch")
    assert value == 0
    assert 'loaded="580.196.11"' in labels
    assert 'installed_module="580.196.11"' in labels
    assert 'userspace="580.196.11"' in labels


def test_mismatch_when_module_differs(tmp_path):
    output = _run(tmp_path, loaded="580.173.02", module="580.196.11", userspace="580.173.02")
    value, labels = _value(output, "llm_homelab_nvidia_driver_mismatch")
    assert value == 1
    assert 'loaded="580.173.02"' in labels


def test_mismatch_when_userspace_differs(tmp_path):
    output = _run(tmp_path, loaded="580.173.02", module="580.173.02", userspace="580.196.11")
    assert _value(output, "llm_homelab_nvidia_driver_mismatch")[0] == 1


def test_mismatch_when_proc_missing(tmp_path):
    output = _run(tmp_path, proc_present=False)
    assert _value(output, "llm_homelab_nvidia_driver_mismatch")[0] == 1


def test_output_written_atomically():
    script = SCRIPT.read_text()
    assert PROM_FILE in script
    assert "mktemp" in script
    assert re.search(r"\bmv\b", script)


def test_userspace_picks_highest_version_by_version_order(tmp_path):
    # 580.95.05 sorts after 580.173.02 alphabetically; version order must win.
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "libnvidia-ml.so.580.95.05").write_text("")
    output = _run(tmp_path, loaded="580.173.02", module="580.173.02", userspace="580.173.02")
    value, labels = _value(output, "llm_homelab_nvidia_driver_mismatch")
    assert 'userspace="580.173.02"' in labels
    assert value == 0
