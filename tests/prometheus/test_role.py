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


DISCORD_SECRET_TMPL = ROLE_ROOT / "templates" / "alertmanager-discord-secret.yml.j2"
PLAYBOOK = ROOT / "playbooks" / "08-prometheus.yml"


def _alertmanager_values():
    values = _kps_task()
    start = values.index("          alertmanager:")
    end = values.index("\n          prometheus-node-exporter:", start)
    return values[start:end]


def test_alertmanager_enabled_with_discord_route():  # issue-146 AC4
    am = _alertmanager_values()
    assert "enabled: true" in am
    assert "enabled: false" not in am
    assert 'receiver: "null"' in am
    assert 'notify="discord"' in am
    assert "receiver: discord" in am
    assert "discord_configs:" in am
    assert "send_resolved: true" in am
    assert "repeat_interval: 24h" in am
    assert (
        "webhook_url_file: /etc/alertmanager/secrets/alertmanager-discord-webhook/webhook_url"
        in am
    )
    assert "- alertmanager-discord-webhook" in am


def test_discord_webhook_not_in_helm_values():  # issue-146 AC5
    assert "discord_webhook_url" not in _kps_task()


def test_discord_secret_task_uses_no_log():  # issue-146 AC5
    secret = DISCORD_SECRET_TMPL.read_text()
    assert "kind: Secret" in secret
    assert "name: alertmanager-discord-webhook" in secret
    assert "stringData:" in secret
    assert "webhook_url: {{ discord_webhook_url" in secret
    tasks = TASKS.read_text()
    for name in ("Render Alertmanager Discord webhook Secret",
                 "Apply Alertmanager Discord webhook Secret"):
        start = tasks.index(f"- name: {name}")
        end = tasks.index("\n- name:", start + 1)
        assert "no_log: true" in tasks[start:end], name
    assert tasks.index("Apply Alertmanager Discord webhook Secret") < tasks.index(
        "Deploy kube-prometheus-stack HelmChart addon"
    )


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


def test_discord_secret_manifest_removed_in_always():  # issue-146 AC5 (final review)
    tasks = TASKS.read_text()
    start = tasks.index("- name: Deploy Alertmanager Discord webhook Secret")
    block = tasks[start:tasks.index("\n- name:", start + 1)]
    assert "no_log: true" in block
    body, always = block.split("  always:", 1)
    assert "Apply Alertmanager Discord webhook Secret" in body
    assert "path: /tmp/alertmanager-discord-secret.yml" in always
    assert "state: absent" in always
