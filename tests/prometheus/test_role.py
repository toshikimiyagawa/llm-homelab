"""Static configuration tests for the prometheus Ansible role."""
from pathlib import Path


ROOT = Path(__file__).parents[2]
ROLE_ROOT = ROOT / "roles" / "prometheus"
DEFAULTS = ROLE_ROOT / "defaults" / "main.yml"
TASKS = ROLE_ROOT / "tasks" / "main.yml"


def test_dcgm_exporter_uses_existing_chart_version():
    content = DEFAULTS.read_text()
    assert 'dcgm_exporter_version: "4.8.2"' in content
    assert 'dcgm_exporter_version: "3.3.9"' not in content


def test_dcgm_exporter_helmchart_uses_role_defaults():
    content = TASKS.read_text()
    assert "repo: https://nvidia.github.io/dcgm-exporter/helm-charts" in content
    assert "chart: dcgm-exporter" in content
    assert 'version: "{{ dcgm_exporter_version }}"' in content
    assert 'targetNamespace: "{{ prometheus_namespace }}"' in content
    assert "serviceMonitor:" in content
    assert "enabled: true" in content


def test_dcgm_exporter_rollout_and_scrape_are_verified():
    content = TASKS.read_text()
    assert "rollout status daemonset/dcgm-exporter" in content
    assert 'query=up%7Bjob%3D%22dcgm-exporter%22%7D' in content


SERVICE_TMPL = ROLE_ROOT / "templates" / "llm-homelab-host-status.service.j2"
TIMER_TMPL = ROLE_ROOT / "templates" / "llm-homelab-host-status.timer.j2"


def test_host_status_timer_deployed():  # issue-146 AC1
    tasks = TASKS.read_text()
    assert "llm-homelab-host-status.sh" in tasks
    assert "/usr/local/sbin/llm-homelab-host-status" in tasks
    assert 'mode: "0755"' in tasks
    assert "llm-homelab-host-status.service" in tasks
    assert "llm-homelab-host-status.timer" in tasks
    assert "daemon_reload: true" in tasks
    timer = TIMER_TMPL.read_text()
    assert "OnCalendar=*:0/5" in timer
    assert "Persistent=true" in timer
    service = SERVICE_TMPL.read_text()
    assert "ExecStart=/usr/local/sbin/llm-homelab-host-status" in service
    start = tasks.index("Enable llm-homelab host status timer")
    block = tasks[start:start + 400]
    assert "enabled: true" in block
    assert "state: started" in block
