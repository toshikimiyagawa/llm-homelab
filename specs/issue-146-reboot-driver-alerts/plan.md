# Reboot / NVIDIA Driver Mismatch Discord Alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Detect "reboot required" and "NVIDIA driver loaded/installed mismatch" on llm01 and notify Discord via Alertmanager, without sending chart default alerts.

**Architecture:** A host script run by a systemd timer writes node-exporter textfile metrics; node-exporter reads them through the chart's host-root mount; a PrometheusRule raises alerts labelled `notify=discord`; Alertmanager (newly enabled) routes only those to `discord_configs`, reading the webhook URL from a separate Secret via `webhook_url_file`.

**Tech Stack:** Ansible, k3s HelmChart addon (kube-prometheus-stack 68.4.0), Prometheus Operator CRDs, Alertmanager, node-exporter textfile collector, systemd, bash, pytest static tests.

**Spec:** `specs/issue-146-reboot-driver-alerts/spec.md`

## Global Constraints

- Script `/usr/local/sbin/llm-homelab-host-status`; units `llm-homelab-host-status.service` / `.timer` (`OnCalendar=*:0/5`, `Persistent=true`).
- Textfile dir `/var/lib/node_exporter/textfile_collector`; file `llm_homelab_host_status.prom`; write via temp file + `mv`.
- Metrics `llm_homelab_reboot_required`, `llm_homelab_nvidia_driver_mismatch{loaded,installed_module,userspace}`.
- node-exporter flag `--collector.textfile.directory=/host/root/var/lib/node_exporter/textfile_collector`; keep chart default `extraArgs` (filesystem / netdev excludes) verbatim.
- `alertmanager.enabled: true`; default receiver `"null"`; route `notify="discord"` → receiver `discord`; `send_resolved: true`; `repeat_interval: 24h`.
- Secret `alertmanager-discord-webhook` (namespace `monitoring`, key `webhook_url`) from SOPS `discord_webhook_url`; `alertmanagerSpec.secrets: [alertmanager-discord-webhook]`; `webhook_url_file: /etc/alertmanager/secrets/alertmanager-discord-webhook/webhook_url`.
- PrometheusRule `llm-homelab-host` in `monitoring` with label `release: kube-prometheus-stack`.
- Alerts: `NvidiaDriverMismatch` (`== 1` for 5m, critical), `NodeRebootRequired` (`== 1` for 1h, warning), `HostStatusMetricsMissing` (absent or mtime > 1800s, for 15m, warning). All `notify: discord`.
- Every task touching `discord_webhook_url` has `no_log: true`; the URL never appears in `valuesContent` or the repo.

## Review Focus

- Script on a host without NVIDIA module loaded: must emit mismatch 1, not crash and leave a stale file (Task 1 test asserts the missing-`/proc` branch).
- Partial write read by node-exporter: atomic rename (Task 1 test asserts temp + `mv`).
- Default chart alerts leaking to Discord: root receiver must be `"null"` (Task 3 test).
- Secret leaking into HelmChart manifest: `discord_webhook_url` must not appear in the kube-prometheus-stack task (Task 3 test).
- Stale metrics hiding problems: mtime-based expression (Task 2 test).

## File Structure

- `roles/prometheus/files/llm-homelab-host-status.sh`: host script.
- `roles/prometheus/templates/llm-homelab-host-status.service.j2`, `.timer.j2`: systemd units.
- `roles/prometheus/templates/llm-homelab-host-rules.yml.j2`: PrometheusRule.
- `roles/prometheus/templates/alertmanager-discord-secret.yml.j2`: Secret.
- `roles/prometheus/tasks/main.yml`, `roles/prometheus/defaults/main.yml`: tasks / defaults.
- `playbooks/08-prometheus.yml`: cache `discord_webhook_url`.
- `secrets/infra.sops.yml`: `discord_webhook_url` (already added by the human; commit it).
- `tests/prometheus/test_role.py`, `tests/prometheus/test_host_status_script.py`, `tests/secrets/test_sops_policy.py`.
- `docs/software-stack.md`, `docs/operations.md`, `docs/security-and-secrets.md`.

## Implementation Sequence

Follow `tasks.md` in order. Tasks 1–4 are the code PR. Task 5 (apply + live checks) runs after the human merges the PR.
