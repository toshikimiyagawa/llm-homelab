# Tasks: issue-146 再起動待ち・NVIDIA ドライバ不一致の Discord 通知

> 実装 agent は `spec.md` と `plan.md` を読み、この tasks を過不足なく実装する。`specs/` 配下は実装中に変更しない。
> 値は `plan.md` の Global Constraints を正とする。

## Task 1: ホスト状態スクリプトと systemd timer

**Files**: Create `roles/prometheus/files/llm-homelab-host-status.sh`、`roles/prometheus/templates/llm-homelab-host-status.{service,timer}.j2`、`tests/prometheus/test_host_status_script.py`。Modify `roles/prometheus/tasks/main.yml`、`roles/prometheus/defaults/main.yml`。

**Interfaces**
- Produces: スクリプトは環境変数 `PROC_NVIDIA_VERSION`（既定 `/proc/driver/nvidia/version`）、`REBOOT_REQUIRED_FILE`（既定 `/var/run/reboot-required`）、`TEXTFILE_DIR`（既定 Global Constraints の dir）、`MODINFO_VERSION_CMD`（既定 `modinfo -F version nvidia`）、`NVML_LIB_GLOB`（既定 `/usr/lib/x86_64-linux-gnu/libnvidia-ml.so.*.*`）で入力を差し替えられる（テスト用）。

**Steps**
- [ ] テストを書く（`subprocess` でスクリプトを bash 実行、tmp_path に偽の入力を置く）:
  - `test_reboot_required_reflects_file`: ファイルあり → `llm_homelab_reboot_required 1`、なし → `0`。
  - `test_mismatch_zero_when_all_versions_equal`: loaded / modinfo / userspace が同じ → `llm_homelab_nvidia_driver_mismatch{...} 0`、ラベルに各版。
  - `test_mismatch_when_module_differs` / `test_mismatch_when_userspace_differs`: どちらかが違えば `1`。
  - `test_mismatch_when_proc_missing`: `/proc` ファイルなし → `1`、スクリプトは exit 0。
  - `test_output_written_atomically`: スクリプト本文に一時ファイルへの書き込みと `mv` がある。出力ファイル名は `llm_homelab_host_status.prom`。
  - `tests/prometheus/test_role.py::test_host_status_timer_deployed`: tasks が script（mode `0755`）、service、timer を配置し timer を `enabled: true`、`state: started`、`daemon_reload: true`。timer テンプレートに `OnCalendar=*:0/5` と `Persistent=true`。
- [ ] `uv run --with pytest pytest -q tests/prometheus` で RED を確認。
- [ ] スクリプトとタスクを実装し GREEN。
- [ ] Commit: `feat(issue-146): ホスト状態を textfile メトリクスとして出力する`

**AC**: AC-1, AC-2

## Task 2: node-exporter textfile collector と PrometheusRule

**Files**: Create `roles/prometheus/templates/llm-homelab-host-rules.yml.j2`。Modify `roles/prometheus/tasks/main.yml`、`tests/prometheus/test_role.py`。

**Steps**
- [ ] テスト:
  - `test_node_exporter_reads_textfile_dir`: kube-prometheus-stack の values に `prometheus-node-exporter:` と `--collector.textfile.directory=/host/root/var/lib/node_exporter/textfile_collector`、および chart 既定の `--collector.filesystem.mount-points-exclude` と `--collector.filesystem.fs-types-exclude` を含む。
  - `test_host_rules_define_three_alerts`: テンプレートに `kind: PrometheusRule`、`release: kube-prometheus-stack`、3 つの alert 名、`llm_homelab_nvidia_driver_mismatch == 1` と `for: 5m`、`llm_homelab_reboot_required == 1` と `for: 1h`、`absent(llm_homelab_reboot_required)` と `node_textfile_mtime_seconds` と `1800`、`notify: discord` が 3 回。
  - `test_host_rules_applied`: tasks がテンプレートを render → `k3s kubectl apply` → /tmp の一時ファイル削除。
- [ ] RED → 実装 → GREEN。chart 既定 `extraArgs` は chart 68.4.0 の `prometheus-node-exporter` values からそのまま写す。
- [ ] Commit: `feat(issue-146): textfile collector とアラートルールを追加する`

**AC**: AC-3, AC-7

## Task 3: Alertmanager と Discord 通知

**Files**: Create `roles/prometheus/templates/alertmanager-discord-secret.yml.j2`。Modify `roles/prometheus/tasks/main.yml`、`playbooks/08-prometheus.yml`、`tests/prometheus/test_role.py`、`tests/secrets/test_sops_policy.py`、`secrets/infra.sops.yml`（人間が追加済みの変更をコミットするのみ）。

**Steps**
- [ ] 着手前に、chart 68.4.0 が使う Alertmanager image の版で `discord_configs.webhook_url_file` が使えることを確認し、ledger に記録する。使えなければ STOP。
- [ ] テスト:
  - `test_alertmanager_enabled_with_discord_route`: values に `alertmanager:` 配下で `enabled: true`、`receiver: "null"`、`notify="discord"` の matcher、`discord_configs`、`send_resolved: true`、`repeat_interval: 24h`、`webhook_url_file: /etc/alertmanager/secrets/alertmanager-discord-webhook/webhook_url`、`alertmanager-discord-webhook` を `secrets` に含む。`enabled: false` が alertmanager 節にない。
  - `test_discord_webhook_not_in_helm_values`: kube-prometheus-stack の HelmChart タスクに `discord_webhook_url` が現れない。
  - `test_discord_secret_task_uses_no_log`: Secret の render / apply タスクに `no_log: true`。テンプレートは `discord_webhook_url` を `stringData.webhook_url` に入れる。
  - `test_prometheus_playbook_caches_discord_webhook`: playbook に `discord_webhook_url` の set_fact と `no_log: true`。
  - `tests/secrets/test_sops_policy.py::test_infra_sops_file_is_encrypted_and_has_required_keys` に `discord_webhook_url` を追加。
- [ ] RED → 実装 → GREEN。Secret は kube-prometheus-stack の HelmChart より前に apply する（namespace が無ければ作る）。
- [ ] Commit: `feat(issue-146): Alertmanager を有効化し Discord へ通知する`

**AC**: AC-4, AC-5, AC-6

## Task 4: docs、検証、PR

**Steps**
- [ ] docs テスト（`tests/prometheus/test_role.py`）:
  - `test_docs_describe_discord_alerts`: `docs/software-stack.md` に `Alertmanager` と `Discord`、`docs/operations.md` に `NvidiaDriverMismatch`、`NodeRebootRequired`、`HostStatusMetricsMissing`、`amtool`、`discord_webhook_url`、`docs/security-and-secrets.md` に `discord_webhook_url`。
- [ ] RED → docs 更新 → GREEN。operations には通知を受けたときの対応（再起動計画、`nvidia-smi` で mismatch 確認）、Webhook の登録・ローテーション、テスト通知手順を書く。
- [ ] `uvx pytest -q`、`uvx yamllint roles/prometheus/ playbooks/08-prometheus.yml`、`uvx --from ansible-lint ansible-lint roles/prometheus/ playbooks/08-prometheus.yml` が pass（AC-9）。
- [ ] sdd-reviewer → `.sdd/state.json` リセット → PR（`sdd:tier-2`）→ CI pass。マージは人間。
- [ ] Commit: `docs(issue-146): Discord 通知の運用手順を追記する`

**AC**: AC-8, AC-9

## Task 5: 実機適用と検証（PR マージ後）

**Steps**
- [ ] `ansible-playbook -i inventory/hosts.yml playbooks/08-prometheus.yml` が成功し、Alertmanager Pod が Ready（AC-10）。
- [ ] Prometheus で `llm_homelab_reboot_required` と `llm_homelab_nvidia_driver_mismatch` が取得でき、値が 0（AC-11）。
- [ ] Alertmanager Pod で `amtool alert add TestDiscordNotification notify=discord severity=warning --annotation=summary=...` を投入し、人間が Discord で受信を確認（AC-12）。
- [ ] `Watchdog` が Alertmanager に届いていて、`alertmanager_notifications_total{integration="discord"}` がテスト通知分のみ（AC-13）。
- [ ] MemAvailable ≥ 8GiB を確認。`.sdd/tasks.json` を completed にする。

**AC**: AC-10, AC-11, AC-12, AC-13
