# Spec: Alertmanager 設定を Ansible 管理の Secret にする（issue #146 追補）

Status: frozen
Tier: 1
Supersedes: `specs/issue-146-reboot-driver-alerts/spec.md` の「含む 3」のうち Webhook URL の渡し方と values での設定、受け入れ基準 4・5

## 意図

issue #146 の実機適用（Task 5）で、Alertmanager が起動しなかった。
chart 68.4.0 の Prometheus Operator v0.79.2 は `discord_configs.webhook_url_file` を解釈できず、
`provision alertmanager configuration: failed to initialize from secret: no discord webhook URL provided` で reconcile に失敗する。
Operator が `webhook_url_file` に対応するのは v0.85.0 より後（リリース未確認）で、chart のアップグレードはリスクが大きい。
そこで spec の STOP 条件に従って人間に判断を仰ぎ、案 1（2027-01-01 承認）を採った。Alertmanager の設定ファイル全体を
Ansible が Secret として作り、chart にはその Secret を使わせる。

## 変更内容

- Ansible が `monitoring` namespace に Secret `alertmanager-llm-homelab-config`（キー `alertmanager.yaml`）を作る。
  - render と apply は `no_log: true` の block で行い、一時マニフェストは `always` で削除する。
  - 中身は chart 68.4.0 既定の `global`（`resolve_timeout: 5m`）、`inhibit_rules`、`templates` を維持する。
  - route は root receiver `"null"`、`group_by: ['namespace']`、`group_wait: 30s`、`group_interval: 5m`（chart 既定）、
    `repeat_interval: 24h`。子 route は `notify="discord"` → receiver `discord` のみ。
  - receiver `discord` は `discord_configs` に `webhook_url`（SOPS の `discord_webhook_url`）と `send_resolved: true` を持つ。
- kube-prometheus-stack の values は `alertmanager.enabled: true` とし、`alertmanagerSpec.useExistingSecret: true`、
  `alertmanagerSpec.configSecret: alertmanager-llm-homelab-config` にする。`alertmanager.config` と
  `alertmanagerSpec.secrets` は values に書かない。
- 旧 Secret `alertmanager-discord-webhook` は作らず、存在すれば削除する（冪等）。
- docs の Webhook ローテーション手順とシークレット説明を新しい方式に合わせる。

## 含まない

- chart / Operator のアップグレード。
- アラートルール、ホスト状態スクリプト、timer の変更。

## 受け入れ基準

1. Secret テンプレートが上記の `alertmanager.yaml`（root `"null"`、`notify="discord"` route、`discord_configs` の
   `webhook_url` と `send_resolved: true`、`repeat_interval: 24h`、chart 既定の `inhibit_rules`）を生成し、
   レンダリング結果が YAML として妥当である。
2. Secret の render / apply は `no_log: true` の block 内にあり、`always` で一時ファイルを削除し、HelmChart 適用より前に実行される。
3. HelmChart の values が `useExistingSecret: true` と `configSecret: alertmanager-llm-homelab-config` を持ち、
   `discord_webhook_url`、`webhook_url_file`、`alertmanager-discord-webhook` を含まない。
4. 旧 Secret `alertmanager-discord-webhook` を `--ignore-not-found` で削除するタスクがある。
5. docs（operations / security-and-secrets / software-stack）が新しい方式を説明し、`webhook_url_file` に触れない。
6. `uvx pytest -q`、yamllint、ansible-lint（新規違反なし）が pass する。
7. （実機）playbook が成功し、Alertmanager が Reconciled=True で Pod が Ready。
8. （実機）`notify=discord` のテストアラートが Discord に届くことを人間が確認する。Watchdog は Discord に送られない。
