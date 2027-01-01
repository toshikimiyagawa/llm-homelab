# Spec: issue-146 再起動待ち・NVIDIA ドライバ不一致の Discord 通知

**Status**: draft
**Tier**: 2
**Issue**: #146
**Created**: 2027-01-01

## 目的

unattended-upgrades が NVIDIA ドライバの userspace を更新すると、カーネルモジュールとの不一致
（`Driver/library version mismatch`）が起き、再起動まで新しい GPU コンテナが起動できない。
既存コンテナは動き続けるため気づけず、2027-01-01 の vLLM 入れ替えで約 70 分停止した。

unattended-upgrades は継続し（人間決定、#146 方針 b）、「再起動待ち」と「NVIDIA ドライバ不一致」を
監視で検知して Discord に通知する。再起動のタイミングは人間が判断する。

## 決定事項（人間が決定）

- unattended-upgrades は継続する。NVIDIA パッケージの blacklist / hold はしない。
- 通知先は Discord。
- 方式は案A: kube-prometheus-stack の Alertmanager を有効化し、PrometheusRule でルールを管理し、
  Alertmanager の `discord_configs` で送る。既存の `alertmanager.enabled: false` の判断を変更する。
- Discord へは指定したアラートだけを送り、chart 既定ルール（35 個、k3s で誤報あり）は送らない。

## スコープ

### 含む

1. **ホスト側の状態メトリクス**（`roles/prometheus` に追加）
   - スクリプト `/usr/local/sbin/llm-homelab-host-status` を配置し、systemd service + timer で 5 分ごとに実行する。
   - node-exporter textfile collector 形式で `/var/lib/node_exporter/textfile_collector/llm_homelab_host_status.prom`
     に一時ファイル経由の atomic rename で書き出す。
   - メトリクス:
     - `llm_homelab_reboot_required`: `/var/run/reboot-required` が存在すれば 1、なければ 0。
     - `llm_homelab_nvidia_driver_mismatch`: 読み込み中のモジュール版（`/proc/driver/nvidia/version`）と
       インストール済みモジュール版（`modinfo -F version nvidia`）が異なれば 1、同じなら 0。
       ラベル `loaded` と `installed` に各版を付ける。`/proc/driver/nvidia/version` がない場合も 1。
2. **node-exporter**: textfile collector のディレクトリを、chart のホストルート mount 経由で読む設定を追加する。
   chart 既定の `extraArgs`（filesystem / netdev の除外設定）は維持する。
3. **Alertmanager**: `alertmanager.enabled: true`。設定:
   - 既定 receiver は通知しない `null`。
   - ラベル `notify="discord"` を持つアラートだけを receiver `discord` に送る（`discord_configs`、`send_resolved: true`）。
   - `repeat_interval: 24h`。
   - Webhook URL は SOPS の `discord_webhook_url` から渡し、ログに出さない（`no_log: true`）。
4. **PrometheusRule** `llm-homelab-host`（`monitoring` namespace、Prometheus の ruleSelector に一致するラベル）:
   - `NvidiaDriverMismatch`: `llm_homelab_nvidia_driver_mismatch == 1` が 5 分継続、`severity: critical`、`notify: discord`。
   - `NodeRebootRequired`: `llm_homelab_reboot_required == 1` が 1 時間継続、`severity: warning`、`notify: discord`。
   - `HostStatusMetricsMissing`: `llm_homelab_reboot_required` が 30 分以上取得できない（`absent`）、
     `severity: warning`、`notify: discord`。
   - annotation に、原因と対応（再起動計画、`docs/operations.md` の該当節）を日本語で書く。
5. docs: `docs/software-stack.md`（Alertmanager 有効化の理由、通知の流れ）、
   `docs/operations.md`（通知を受けたときの対応、Webhook の登録・ローテーション、テスト通知の方法）、
   `docs/security-and-secrets.md`（`discord_webhook_url` を SOPS で管理）。
6. static tests と lint。

### 含まない

- chart 既定ルールの Discord 通知、既定ルールの修正・無効化。
- GPU 温度、メモリ残量など他のアラート（follow-up）。
- 自動再起動。
- Grafana の通知設定。
- `/var/lib/node_exporter` 以外の textfile メトリクス。

## 受け入れ基準

1. `roles/prometheus` がスクリプト、systemd service、timer（5 分間隔、`Persistent=true`）を配置し、timer を enabled/started にする。
2. スクリプトは 2 つのメトリクスを textfile collector 形式で atomic に書き出し、上記の判定規則に従う。
3. node-exporter の values が textfile collector ディレクトリを指定し、chart 既定の除外設定を維持する。
4. kube-prometheus-stack の values で `alertmanager.enabled: true`、既定 receiver `null`、
   `notify="discord"` の route が `discord_configs`（`send_resolved: true`）に送り、`repeat_interval: 24h`。
5. Webhook URL は `discord_webhook_url` から与えられ、リポジトリに平文で存在せず、それを扱うタスクは `no_log: true`。
6. `secrets/infra.sops.yml` が `discord_webhook_url` キーを持つ（SOPS 暗号化済み）。
7. PrometheusRule が 3 つのアラートを上記の式・継続時間・ラベルで定義する。
8. docs が上記 5 の内容を説明する。
9. `uvx pytest -q`、yamllint、ansible-lint が pass する。
10. （実機）`ansible-playbook playbooks/08-prometheus.yml` が成功し、Alertmanager Pod が Ready。
11. （実機）Prometheus で 2 つのメトリクスが取得でき、現在値が 0 である。
12. （実機）`notify="discord"` のテストアラートを Alertmanager に投入し、Discord に届くことを人間が確認する。
13. （実機）chart 既定ルールのアラートが Discord に送られていない（Alertmanager の通知ログで確認）。

## STOP 条件

- `discord_webhook_url` が SOPS に登録されていない。
- Alertmanager 有効化でホストのメモリ available が 8GiB を下回る。
- Discord にテスト通知が届かない。

## 参考

- Alertmanager `discord_config`（v0.25 以降）
- kube-prometheus-stack 68.4.0 values（`alertmanager.config`、`prometheus-node-exporter.extraArgs`）
