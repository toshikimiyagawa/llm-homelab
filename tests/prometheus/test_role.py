"""Static configuration tests for the prometheus Ansible role."""
import json
from pathlib import Path

import pytest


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


RULES_TMPL = ROLE_ROOT / "templates" / "llm-homelab-host-rules.yml.j2"


def _kps_task():
    tasks = TASKS.read_text()
    start = tasks.index("- name: Deploy kube-prometheus-stack HelmChart addon")
    end = tasks.index("\n- name:", start + 1)
    return tasks[start:end]


def test_node_exporter_reads_textfile_dir():  # issue-146 AC3
    values = _kps_task()
    assert "prometheus-node-exporter:" in values
    assert (
        "--collector.textfile.directory=/host/root/var/lib/node_exporter/textfile_collector"
        in values
    )
    assert "--collector.filesystem.mount-points-exclude=" in values
    assert "--collector.filesystem.fs-types-exclude=" in values


def test_host_rules_define_three_alerts():  # issue-146 AC7
    rules = RULES_TMPL.read_text()
    assert "kind: PrometheusRule" in rules
    assert "release: kube-prometheus-stack" in rules
    for name in ("NvidiaDriverMismatch", "NodeRebootRequired", "HostStatusMetricsMissing"):
        assert f"alert: {name}" in rules
    assert "llm_homelab_nvidia_driver_mismatch == 1" in rules
    assert "for: 5m" in rules
    assert "llm_homelab_reboot_required == 1" in rules
    assert "for: 1h" in rules
    assert "absent(llm_homelab_reboot_required)" in rules
    assert "node_textfile_mtime_seconds" in rules
    assert "1800" in rules
    assert "for: 15m" in rules
    assert rules.count("notify: discord") == 3


def test_host_rules_applied():  # issue-146 AC7
    tasks = TASKS.read_text()
    assert "llm-homelab-host-rules.yml.j2" in tasks
    assert "/tmp/llm-homelab-host-rules.yml" in tasks
    start = tasks.index("- name: Apply llm-homelab host PrometheusRule")
    assert "k3s kubectl apply -f /tmp/llm-homelab-host-rules.yml" in tasks[start:start + 400]


AM_CONFIG_SECRET_TMPL = ROLE_ROOT / "templates" / "alertmanager-config-secret.yml.j2"
OLD_DISCORD_SECRET_TMPL = ROLE_ROOT / "templates" / "alertmanager-discord-secret.yml.j2"
PLAYBOOK = ROOT / "playbooks" / "08-prometheus.yml"


def _alertmanager_values():
    values = _kps_task()
    start = values.index("          alertmanager:")
    end = values.index("\n          prometheus-node-exporter:", start)
    return values[start:end]


def _task_block(tasks, name):
    start = tasks.index(f"- name: {name}")
    end = tasks.find("\n- name:", start + 1)
    return tasks[start:] if end == -1 else tasks[start:end]


def test_alertmanager_config_secret_template():  # issue-146 config-secret AC1
    secret = AM_CONFIG_SECRET_TMPL.read_text()
    assert "kind: Secret" in secret
    assert "name: alertmanager-llm-homelab-config" in secret
    assert "alertmanager.yaml: |" in secret
    for expected in (
        "resolve_timeout: 5m",
        "inhibit_rules:",
        "alertname = InfoInhibitor",
        'receiver: "null"',
        "group_by: ['namespace']",
        "repeat_interval: 24h",
        'notify="discord"',
        "receiver: discord",
        "discord_configs:",
        "webhook_url: {{ discord_webhook_url | to_json }}",
        "send_resolved: true",
        "/etc/alertmanager/config/*.tmpl",
    ):
        assert expected in secret, expected
    assert "webhook_url_file" not in secret
    assert not OLD_DISCORD_SECRET_TMPL.exists()


def test_alertmanager_config_secret_renders_valid_yaml():  # issue-146 config-secret AC1
    yaml = pytest.importorskip("yaml")
    jinja2 = pytest.importorskip("jinja2")
    env = jinja2.Environment()
    env.filters["to_json"] = json.dumps
    rendered = env.from_string(AM_CONFIG_SECRET_TMPL.read_text()).render(
        prometheus_namespace="monitoring",
        discord_webhook_url="https://discord.example.invalid/api/webhooks/1/a:b#c",
    )
    docs = [d for d in yaml.safe_load_all(rendered) if d]
    secret = next(d for d in docs if d["kind"] == "Secret")
    config = yaml.safe_load(secret["stringData"]["alertmanager.yaml"])
    assert config["route"]["receiver"] == "null"
    assert config["route"]["repeat_interval"] == "24h"
    assert config["route"]["routes"] == [
        {"receiver": "discord", "matchers": ['notify="discord"']}
    ]
    discord = next(r for r in config["receivers"] if r["name"] == "discord")
    assert discord["discord_configs"] == [{
        "webhook_url": "https://discord.example.invalid/api/webhooks/1/a:b#c",
        "send_resolved": True,
    }]


def test_alertmanager_values_use_existing_secret():  # issue-146 config-secret AC3
    am = _alertmanager_values()
    assert "enabled: true" in am
    assert "useExistingSecret: true" in am
    assert "configSecret: alertmanager-llm-homelab-config" in am
    assert "config:" not in am.replace("configSecret:", "")
    kps = _kps_task()
    for forbidden in ("discord_webhook_url", "webhook_url_file", "alertmanager-discord-webhook"):
        assert forbidden not in kps, forbidden


def test_alertmanager_config_secret_task_block():  # issue-146 config-secret AC2
    tasks = TASKS.read_text()
    block = _task_block(tasks, "Deploy Alertmanager config Secret")
    head, always = block.split("  always:", 1)
    assert "no_log: true" in head.split("  block:", 1)[0]
    assert "src: alertmanager-config-secret.yml.j2" in head
    assert "k3s kubectl apply -f /tmp/alertmanager-config-secret.yml" in head
    assert "path: /tmp/alertmanager-config-secret.yml" in always
    assert "state: absent" in always
    assert tasks.index("- name: Deploy Alertmanager config Secret") < tasks.index(
        "Deploy kube-prometheus-stack HelmChart addon"
    )
    assert "alertmanager-discord-secret" not in tasks


def test_old_discord_webhook_secret_removed():  # issue-146 config-secret AC4
    block = _task_block(TASKS.read_text(), "Remove legacy Alertmanager Discord webhook Secret")
    assert "delete secret alertmanager-discord-webhook --ignore-not-found" in block


def test_prometheus_playbook_caches_discord_webhook():  # issue-146 AC5
    playbook = PLAYBOOK.read_text()
    start = playbook.index("- name: Cache Discord webhook URL")
    block = playbook[start:start + 300]
    assert "discord_webhook_url: \"{{ discord_webhook_url }}\"" in block
    assert "no_log: true" in block


def test_docs_describe_discord_alerts():  # issue-146 AC8
    stack = (ROOT / "docs/software-stack.md").read_text()
    ops = (ROOT / "docs/operations.md").read_text()
    sec = (ROOT / "docs/security-and-secrets.md").read_text()
    assert "Alertmanager" in stack and "Discord" in stack
    start = ops.index("## 再起動待ち・NVIDIA ドライバ不一致の通知")
    section = ops[start:ops.index("\n## ", start + 1)]
    for word in (
        "NvidiaDriverMismatch",
        "NodeRebootRequired",
        "HostStatusMetricsMissing",
        "amtool",
        "discord_webhook_url",
        "nvidia-smi",
    ):
        assert word in section, word
    assert "discord_webhook_url" in sec
    for doc in (stack, ops, sec):
        assert "webhook_url_file" not in doc
        assert "alertmanager-discord-webhook" not in doc
    assert "alertmanager-llm-homelab-config" in sec


PROM_STS = "prometheus-kube-prometheus-stack-prometheus"


def test_prometheus_role_does_not_depend_on_items0():  # issue-150 AC1
    assert "items[0]" not in TASKS.read_text()


def test_prometheus_and_grafana_verified_by_ready_replicas():  # issue-150 AC3, AC5
    tasks = TASKS.read_text()
    prom = _task_block(tasks, "Verify Prometheus pod is Running")
    assert f"get statefulset {PROM_STS}" in prom
    assert "jsonpath='{.status.readyReplicas}'" in prom
    assert 'failed_when: prometheus_ready.stdout != "1"' in prom
    assert "changed_when: false" in prom
    grafana = _task_block(tasks, "Verify Grafana pod is Running")
    assert "get deployment kube-prometheus-stack-grafana" in grafana
    assert "jsonpath='{.status.readyReplicas}'" in grafana
    assert 'failed_when: grafana_ready.stdout != "1"' in grafana
    assert "changed_when: false" in grafana


def test_scrape_checks_exec_into_prometheus_statefulset():  # issue-150 AC4, AC5
    tasks = TASKS.read_text()
    for name in ("Verify node-exporter metrics are scraped by Prometheus",
                 "Verify DCGM Exporter metrics are scraped by Prometheus"):
        task = _task_block(tasks, name)
        assert f"exec statefulset/{PROM_STS}" in task, name
        assert "changed_when: false" in task, name
