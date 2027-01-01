# Spec: issue-146 再起動待ち・NVIDIA ドライバ不一致の Discord 通知

**Status**: frozen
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
     - `llm_homelab_nvidia_driver_mismatch`: 読み込み中のモジュール版（`/proc/driver/nvidia/version`）が、
       インストール済みモジュール版（`modinfo -F version nvidia`）または userspace ライブラリ版
       （`libnvidia-ml.so.<version>` のファイル名の版）のどちらかと異なれば 1、両方と同じなら 0。
       ラベル `loaded`、`installed_module`、`userspace` に各版を付ける。`/proc/driver/nvidia/version` がない場合も 1。
       （2027-01-01 の障害時は loaded=580.173.02、modinfo=580.196.11 で、この判定で検知できたことを実機ログで確認済み。
       userspace の比較は、モジュール更新が遅れる配布形態でも検知するための追加判定。builder 判断）
2. **node-exporter**: textfile collector のディレクトリを、chart のホストルート mount 経由で読む設定を追加する。
   chart 既定の `extraArgs`（filesystem / netdev の除外設定）は維持する。
3. **Alertmanager**: `alertmanager.enabled: true`。設定:
   - 既定 receiver は通知しない `null`。
   - ラベル `notify="discord"` を持つアラートだけを receiver `discord` に送る（`discord_configs`、`send_resolved: true`）。
   - `repeat_interval: 24h`。
   - Webhook URL は SOPS の `discord_webhook_url` から、独立した Kubernetes Secret（`monitoring` namespace）として渡し、
     `alertmanagerSpec.secrets` で mount して `discord_configs.webhook_url_file` で読む。HelmChart の `valuesContent`
     には平文で入れない。Secret を作るタスクは `no_log: true`。（builder 判断: HelmChart マニフェストや Helm release に
     平文を残さないため。`webhook_url_file` は Alertmanager PR #3565 で追加。実装時に chart 68.4.0 の Alertmanager
     image が対応していることを確認し、未対応なら STOP）
   - Alertmanager のストレージは chart 既定（emptyDir）のままとする。再起動で silence と通知履歴は消え、
     同じアラートが再通知されうるが、`repeat_interval: 24h` の運用では許容する（builder 判断）。
4. **PrometheusRule** `llm-homelab-host`（`monitoring` namespace、Prometheus の ruleSelector に一致するラベル）:
   - `NvidiaDriverMismatch`: `llm_homelab_nvidia_driver_mismatch == 1` が 5 分継続、`severity: critical`、`notify: discord`。
   - `NodeRebootRequired`: `llm_homelab_reboot_required == 1` が 1 時間継続、`severity: warning`、`notify: discord`。
   - `HostStatusMetricsMissing`: `absent(llm_homelab_reboot_required)`、または textfile の更新時刻
     （`node_textfile_mtime_seconds{file="llm_homelab_host_status.prom"}`）が 30 分以上古い状態が 15 分継続、
     `severity: warning`、`notify: discord`。timer / スクリプト停止で古い 0 が残り続けるのを検知するため（builder 判断）。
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
5. Webhook URL は `discord_webhook_url` から独立した Secret として与えられ、`discord_configs` は `webhook_url_file` を使う。
   HelmChart の `valuesContent` と リポジトリに平文で存在せず、Secret を扱うタスクは `no_log: true`。
6. `secrets/infra.sops.yml` が `discord_webhook_url` キーを持つ（SOPS 暗号化済み）。**人間が実装開始前に登録する**（前提条件）。
7. PrometheusRule が 3 つのアラートを上記の式・継続時間・ラベルで定義する。
8. docs が上記 5 の内容を説明する。
9. `uvx pytest -q`、yamllint、ansible-lint が pass する。
10. （実機）`ansible-playbook playbooks/08-prometheus.yml` が成功し、Alertmanager Pod が Ready。
11. （実機）Prometheus で 2 つのメトリクスが取得でき、現在値が 0 である。
12. （実機）`notify="discord"` のテストアラートを Alertmanager に投入し、Discord に届くことを人間が確認する。
13. （実機）chart 既定ルールのアラート（例: `Watchdog`）が Alertmanager に届いていて、かつ Discord には送られていない
    （`alertmanager_notifications_total{integration="discord"}` がテスト通知分しか増えていないことで確認）。

## 前提条件

- 人間が Discord の Webhook を作成し、`sops secrets/infra.sops.yml` で `discord_webhook_url` を登録してから実装を開始する。

## STOP 条件

- `discord_webhook_url` が SOPS に登録されていない。
- chart 68.4.0 の Alertmanager が `discord_configs.webhook_url_file` に対応していない。
- Alertmanager 有効化でホストのメモリ available が 8GiB を下回る。
- Discord にテスト通知が届かない。

## 参考

- Alertmanager `discord_config`（v0.25 以降）
- kube-prometheus-stack 68.4.0 values（`alertmanager.config`、`prometheus-node-exporter.extraArgs`）
