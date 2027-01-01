# Operations

## 現在の進捗

2026-05-28時点:

- Ubuntu 26.04 LTSインストール済み。
- SSHログイン可能。
- ホスト名は`llm01`に設定済み。
- `/var/lib/rancher`と`/opt`のストレージ分離は設定済み。
- GTX 1650のみ装着済み。
- Ansible inventory、preflight、基本OS設定roleは作成済み。
- 基本OS設定playbookは適用済み。timezone、ベースパッケージ、`/opt`配下のデータディレクトリをAnsible管理している。
- NVIDIA 575 open driver roleは作成済み、適用済み。Ubuntu 26.04では実ドライバ580.159.03として導入されている。
- NVIDIA Container Toolkit 1.19.1は導入済み。
- k3s v1.35.5+k3s1は導入済み。`llm01`はReady。
- k3s containerd設定で`nvidia-container-runtime`検出済み。
- NVIDIA Device Plugin 0.17.1は導入済み。`llm01`は`nvidia.com/gpu: 1`を公開している。
- Kubernetes上の一時Jobで`runtimeClassName: nvidia`と`nvidia.com/gpu: 1`を指定し、Pod内`nvidia-smi`実行確認済み。
- Tailscale、監視、ワークロードは未構築。
- RTX Pro 6000は未装着。2026-05-29または2026-05-30に装着予定。
- 初期構築用に`toshiki ALL=(ALL) NOPASSWD: ALL`を一時設定中。構築完了後に削除または限定化する。

## 構築フロー

### Phase 0: 手動セットアップ

人間が実施する。

1. Ubuntu 26.04 LTSをインストールする。
2. ユーザー作成、sudoers設定を行う。
3. OpenSSH Serverをインストールする。
4. Macから接続できるようSSH公開鍵を登録する。
5. 固定IPまたはTailscale前提のネットワークを設定する。
6. BIOS設定を確認する。

BIOS必須設定:

- Secure Boot: Disabled
- Above 4G Decoding: Enabled
- Re-Size BAR Support: Enabled
- IOMMU: Enabled

### 構築前プリフライト

Ansibleを流す前に、Mac側から以下を確認する。

```bash
ssh llm01 hostnamectl
ssh llm01 findmnt /var/lib/rancher
ssh llm01 findmnt /opt
ssh llm01 mokutil --sb-state
ssh llm01 'find /sys/kernel/iommu_groups -maxdepth 1 -type d | wc -l'
ansible all -m ping
```

期待値:

- ホスト名が`llm01`。
- `/var/lib/rancher`と`/opt`が別ファイルシステムとしてマウント済み。
- Secure Bootがdisabled。
- IOMMUグループが作成されている。
- Ansible pingが成功する。

現在のAnsible実行入口:

```bash
ansible-playbook playbooks/00-bootstrap.yml
ansible-playbook playbooks/01-system.yml
ansible-playbook playbooks/02-nvidia.yml
ansible-playbook playbooks/03-container.yml
ansible-playbook playbooks/04-k3s.yml
ansible-playbook playbooks/05-gpu-plugin.yml
ansible-playbook playbooks/10-flux-pro-display.yml
ansible-playbook playbooks/20-ollama.yml
ansible-playbook playbooks/site.yml
```

GPU Pod動作確認は通常構築とは分け、必要時だけ一時Jobとして実行する。

```bash
ansible-playbook playbooks/06-gpu-smoke-test.yml
```

### Phase 1: GTX 1650のみで構築

RTX Pro 6000装着前に実行できる範囲。

```bash
ansible-playbook playbooks/site.yml --skip-tags vllm
```

実施内容:

- OS基本設定
- ストレージ設定
- NVIDIAドライバ575系
- containerd / k3s
- NVIDIA Device Plugin
- Tailscale
- Prometheus / Grafana / node-exporter
- Ollama
- Open WebUI
- SearXNG
- Antec Flux Pro温度ディスプレイ

### Phase 2: RTX Pro 6000追加

2026-05-29または2026-05-30に装着予定。

1. シャットダウンする。
2. 電源ケーブルを抜き、残留電荷を抜く。
3. RTX Pro 6000をPCIe x16_1に装着する。
4. GTX 1650がチップセット側スロットにあることを確認する。
5. 12V-2x6純正ケーブルを挿し込み、急角度で曲がっていないことを確認する。
6. 起動する。
7. BIOSでSecure Boot、Above 4G Decoding、Re-Size BAR、IOMMUを再確認する。
8. OS起動後に`lspci`と`nvidia-smi`で両GPU認識を確認する。
9. GPU UUIDとPCIeリンク幅を取得してinventoryに記録する。
10. vLLMをデプロイする。

装着後の確認コマンド:

```bash
lspci -nn | grep -Ei 'vga|3d|display|nvidia'
nvidia-smi
nvidia-smi -L
sudo lspci -vv -s <RTX_BUS_ID> | grep -E 'LnkCap|LnkSta'
```

```bash
ansible-playbook playbooks/site.yml --tags vllm
```

### Phase 3: 運用

- Grafana: `http://100.x.x.x:3001`
- Open WebUI: `http://100.x.x.x:3000`
- vLLM API: `http://100.x.x.x:8000/v1`
- Ollama API: `http://100.x.x.x:11434`

## 温度監視

## Flux Pro温度表示（Linux代替実装）

Antec公式 `iUnity` は Windows 向けのため、Ubuntu では
`af-pro-display`（`nishtahir/antec-flux-pro-display`）を使って
ケース表示を CPU+GPU 温度で運用する。

前提条件:

- NVIDIA ドライバ導入済み（GPU温度取得に NVML が必要）
- Flux Pro 表示デバイスが USB 接続され、`lsusb` で `2022:0522` が見える
- `udev` ルールでサービス実行ユーザーがデバイスにアクセス可能

導入:

```bash
ansible-playbook playbooks/10-flux-pro-display.yml
```

動作確認（CPU+GPU表示）:

```bash
systemctl is-enabled af-pro-display
systemctl is-active af-pro-display
journalctl -u af-pro-display -n 50 --no-pager
lsusb | grep '2022:0522'
```

期待値:

- `is-enabled` が `enabled`
- `is-active` が `active`
- ケースの温度表示が CPU/GPU の更新に追従する

障害時診断:

```bash
systemctl status af-pro-display
journalctl -u af-pro-display -n 100 --no-pager
lsusb | grep '2022:0522'
udevadm info --name=/dev/bus/usb/$(lsusb | grep '2022:0522' | awk '{print $2 "/" substr($4,1,3)}')
```

エアコンなし環境のため、温度閾値は保守的にする。

```yaml
alerts:
  gpu_temp_warning: 80
  gpu_temp_critical: 85
  cpu_temp_warning: 80
  cpu_temp_critical: 88
  case_temp_warning: 50
  nvme_temp_warning: 65
  nvme_temp_critical: 75
```

`scripts/thermal-guard.sh`を配置し、systemd timerで定期実行する。

## Ollama（GTX 1650 軽量推論）

GTX 1650（4GB VRAM）上で軽量モデルを提供する。`127.0.0.1:11434` のみにバインドし、外部に認証なしで露出しない。

導入:

```bash
ansible-playbook playbooks/20-ollama.yml
```

動作確認:

```bash
# サービス状態
systemctl is-enabled ollama
systemctl is-active ollama

# ログ
journalctl -u ollama -f

# API ヘルスチェック（モデル一覧が返れば正常）
curl http://127.0.0.1:11434/api/tags

# モデル一覧
ollama list

# GTX 1650 の GPU 使用率確認（推論中に上昇することを確認）
nvidia-smi -i 0
```

モデル取得例（GTX 1650 の 4GB VRAM に収まる量子化モデル推奨）:

```bash
ollama pull qwen2.5:0.5b
ollama pull gemma3:1b
```

障害時診断:

```bash
systemctl status ollama
journalctl -u ollama -n 100 --no-pager
cat /etc/systemd/system/ollama.service.d/override.conf
```

## GPUパワーリミット

夏場はRTX Pro 6000を450W制限で運用する可能性がある。

```bash
sudo nvidia-smi -i 1 -pl 450
sudo nvidia-smi -i 1 -pl 600
```

GPU indexは装着後に必ず確認する。固定値を安易に信用しない。

## 初期構築後の後始末

初期構築が安定したら、広すぎるpasswordless sudoを削除または限定化する。

```bash
sudo rm /etc/sudoers.d/codex
sudo visudo -c
```

エージェントによる継続運用が必要な場合は、`NOPASSWD: ALL`ではなく、必要なコマンドだけに限定したsudoersへ置き換える。

## 14TB HDDマウント確認

`/dev/sda` は `/mnt/archive` に UUID 指定で永続マウントする。

```bash
ansible-playbook playbooks/01-system.yml
```

適用後確認:

```bash
findmnt /mnt/archive
lsblk -f | grep -E 'sda|archive'
sudo mount -a
```

期待値:

- `/mnt/archive` が `UUID=...` に対応する ext4 としてマウントされている
- `mount -a` でエラーが発生しない
- 再起動後も `findmnt /mnt/archive` で同じマウントが確認できる

## ヘルスチェック

各Podにliveness/readiness probeを設定する。

| サービス | Probe |
|----------|-------|
| vLLM | `GET /health` |
| Ollama | `GET /` |
| Open WebUI | `GET /health` |

## バックアップ

| 対象 | 重要度 | 戦略 |
|------|--------|------|
| Ansible Playbook | 高 | GitHub |
| Open WebUI会話履歴 | 高 | 定期エクスポート、外付けHDD |
| モデル設定 | 高 | GitHub |
| シークレット | 高 | 1Password |
| Prometheusデータ | 低 | 喪失許容 |
| LLMモデル本体 | 低 | 再ダウンロード |

## Open WebUI の長文対策

Open WebUI から vLLM の Qwen を使う場合、`max_tokens=32000` のような大きい出力上限を長い会話履歴に対して使うと、`vllm.exceptions.VLLMValidationError` で失敗する。

回避策:

1. Open WebUI の `DEFAULT_MODEL_PARAMS` で `max_tokens` を `8192` に保つ。
2. 長い会話では、新しいチャットを開始するか、履歴を要約してから続ける。
3. モデルごとに出力上限を変えたい場合は、Open WebUI のモデル設定で上書きする。

## 外部アクセス（Cloudflare WARP private network）

`llm01` への主な外部アクセス経路は Cloudflare WARP private network とする（issue #128）。端末に Cloudflare One client を導入し、Zero Trust team に `allowed_email` で enroll する。`warp_private_network_cidr` の traffic だけを Split Tunnel Include で WARP に流し、ルーターのインバウンド開放は行わない。

Tailscale は今回撤去しない。当面は併存経路として残し、WARP 側の切り戻しや緊急対応で利用できる状態を維持する。

### Cloudflare 側 Terraform 適用

Cloudflare 側の Tunnel / WARP route / device enrollment / device profile は `infra/cloudflare/` の Terraform を正本にする。Cloudflare UI で作成・変更しない。

前提:

- Cloudflare account / Zero Trust team は存在している
- Zero Trust の Google IdP は設定済み
- `CLOUDFLARE_API_TOKEN` は環境変数で一時的に渡す
- `infra/cloudflare/terraform.tfstate` は secret として扱い commit しない

```bash
cp infra/cloudflare/terraform.tfvars.example infra/cloudflare/terraform.tfvars
export CLOUDFLARE_API_TOKEN="<temporary-token>"
terraform -chdir=infra/cloudflare init
```

`infra/cloudflare/terraform.tfvars` に account ID / zone ID / domain / host ID / allowed email / WARP private network CIDR を設定する。`llm01` の実環境では次の CIDR を使う。

```hcl
warp_private_network_cidr = "192.168.0.0/23"
```

`192.168.0.0/23` は接続元 LAN と衝突しうる。WARP 接続中にローカルネットワークや `llm01` への到達に問題がある場合は、`warp_private_network_cidr` をより狭い範囲に変更して再適用する。

既存 Tunnel がある場合は import する。

```bash
terraform -chdir=infra/cloudflare import cloudflare_zero_trust_tunnel_cloudflared.llm01 <account_id>/<tunnel_id>
terraform -chdir=infra/cloudflare import cloudflare_zero_trust_tunnel_cloudflared_config.llm01 <account_id>/<tunnel_id>
```

import 後または未作成環境では plan を確認する。

```bash
terraform -chdir=infra/cloudflare plan
```

旧公開 hostname 経路から移行する場合、旧 DNS / public-hostname Access resources の destroy は意図した差分である。それ以外の意図しない destroy / replacement が出たら `terraform apply` せず STOP する。差分が意図通りなら適用する。

```bash
terraform -chdir=infra/cloudflare apply
```

作業後、広い権限の `CLOUDFLARE_API_TOKEN` は revoke するか権限を縮小する。Terraform import/apply 後、Cloudflare UI は read-only 扱いにし、変更は Terraform PR 経由で行う。必要なら Zero Trust dashboard read-only 権限を有効化する。

Ansible 用には Terraform output を次のように反映する。

```bash
terraform -chdir=infra/cloudflare output -raw tunnel_id
terraform -chdir=infra/cloudflare output -raw tunnel_token
sops secrets/infra.sops.yml
```

`infra/cloudflare` ディレクトリ内で実行している場合は `terraform output -raw tunnel_token` で同じ値を取得できる。

- `tunnel_id`: `cloudflared_tunnel_id`（非機密）へ反映する。
- `tunnel_token`: `secrets/infra.sops.yml` の `cloudflared_tunnel_token` に格納する。token は機密として扱い、平文ファイルや shell history に残さない。

### Ansible 適用（llm01 側・再現可能）

```bash
ansible-playbook playbooks/22-cloudflare-tunnel.yml
```

`roles/cloudflared` が cloudflared install / `config.yml` / systemd 常駐 / tunnel token 配置 / sshd hardening を冪等に適用する。Cloudflare 側の private network route は Terraform が管理する。

### Cloudflare One client 接続

端末に Cloudflare One client を導入し、Zero Trust team に `allowed_email` で enroll する。device profile の変更は反映まで数分かかることがある。

```bash
warp-cli status
warp-cli settings
```

`warp-cli settings` で WARP profile と `warp_private_network_cidr` の Split Tunnel Include が反映されていることを確認する。

### 接続方法

SSH は標準 ssh で LAN IP に接続する。

```bash
ssh <user>@<llm01-lan-ip>
```

vLLM / Ollama / Open WebUI は WARP 越しに LAN IP / port へ接続する。WARP 経路では追加の Access header は不要。

```bash
curl http://<llm01-lan-ip>:11434/
curl http://<llm01-lan-ip>:8080/health
```

vLLM は環境の公開方法に合わせ、WARP 越しに LAN IP / port または LAN 内向け reverse proxy へ接続する。

```bash
curl http://<llm01-lan-ip>:<vllm-port>/v1/chat/completions \
  -H "Authorization: Bearer dummy" \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen3.8-flash-next-nvfp4","stream":true,"messages":[{"role":"user","content":"hi"}]}'
```

Hermes agent などから検索 tool を使わせる場合、vLLM Deployment は
`--enable-auto-tool-choice`、`--reasoning-parser qwen3`、
`--tool-call-parser qwen3_coder`、
`--default-chat-template-kwargs '{"enable_thinking": false}'` で起動している
必要がある。実機確認では `enable_thinking=false` なしだと `tool_choice:auto`
は受理されても `tool_calls: []` になり、reasoning のみが返った。検索が
必要な質問で tool が呼ばれない場合は、まず Deployment args と vLLM Pod の
rollout 後ログを確認する。

OpenAI-compatible API で tool choice が受理されるかは、WARP 接続後に
次のように確認する。レスポンスが 400 で
`auto tool choice requires --enable-auto-tool-choice` を返す場合、Pod が
新しい args で再起動していない。

```bash
curl http://<llm01-lan-ip>:<vllm-port>/v1/chat/completions \
  -H "Authorization: Bearer dummy" \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen3.8-flash-next-nvfp4","tool_choice":"auto","tools":[{"type":"function","function":{"name":"web_search","description":"Search the web for current information.","parameters":{"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}}}],"messages":[{"role":"user","content":"今日のニュースを検索して要約して"}]}'
```

### 運用検証チェックリスト

- [ ] W-1: Cloudflare One client が `allowed_email` で enroll できる
- [ ] W-2: `warp-cli status` が接続状態を示す
- [ ] W-3: `warp-cli settings` に `warp_private_network_cidr` の Split Tunnel Include がある
- [ ] W-4: WARP 接続状態で `ssh <user>@<llm01-lan-ip>` に標準 ssh でログインできる
- [ ] W-5: WARP 接続状態で Ollama / Open WebUI へ LAN 経由で到達できる
- [ ] W-6: vLLM へ WARP 経由で到達できる
- [ ] W-7: ルーターのインバウンド開放がゼロ
- [ ] W-8: Tailscale が削除されておらず、併存経路として残っている

### ランタイムスモークテスト（llm01 側）

```bash
ansible-playbook playbooks/23-cloudflare-smoke-test.yml
```

`cloudflared.service` の active/enabled、sshd の `PasswordAuthentication no` と `TrustedUserCAKeys` をアサートする。

## vLLM モデル入れ替え（Qwen3.8-Flash-Next-NVFP4）

### モデル取得

モデル取得は Ansible 化しない。llm01 上で、vLLM と同じ固定 image を使う一回限りの Pod で
`/opt/models/Qwen3.8-Flash-Next-NVFP4` に revision 固定で取得する（約 186GB、HF token 不要）。
事前に `/opt` の空きが 250GB 以上あることを確認する。

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: qwen38-download
  namespace: vllm
spec:
  restartPolicy: Never
  nodeSelector:
    kubernetes.io/hostname: llm01
  containers:
    - name: download
      image: vllm/vllm-openai@sha256:fc120ece0a388cc0aa1caad4a9f1cd92113484ab7ec2fd0efadd62585be05bf8
      command: ["python3", "-c"]
      args:
        - |
          from huggingface_hub import snapshot_download
          snapshot_download(repo_id="primitive-ai/Qwen3.8-Flash-Next-NVFP4",
                            revision="e1b0da67618c246d4eccc6dc4cc9f9a1c2f94355",
                            local_dir="/models/Qwen3.8-Flash-Next-NVFP4",
                            max_workers=8)
      volumeMounts:
        - name: models
          mountPath: /models
  volumes:
    - name: models
      hostPath:
        path: /opt/models
        type: Directory
```

```bash
sudo k3s kubectl apply -f qwen38-download.yml
sudo k3s kubectl -n vllm logs -f qwen38-download
sudo k3s kubectl -n vllm delete pod qwen38-download   # Succeeded を確認後
```

取得後、`config.json` と `*.safetensors` が揃っていること（safetensors の数が HF の revision と一致すること）を確認してから `playbooks/09-vllm.yml` を適用する。

### 適用後の確認

- vLLM Pod が Ready、`/v1/models` が `qwen3.8-flash-next-nvfp4` を返す。
- 上記の tool choice smoke request が `finish_reason=tool_calls` を返す。
- `grep MemAvailable /proc/meminfo` が 8GiB 以上。下回る、OOM、readiness が 2400 秒以内に Ready にならない場合は切り戻す。

### 切り戻し（Qwen3.5-122B-A10B-NVFP4）

Qwen3.5 のモデルディレクトリは `/opt/models/Qwen3.5-122B-A10B-NVFP4` に残している。次の値に戻して `ansible-playbook playbooks/09-vllm.yml` を再実行する。`vllm_model` と `vllm_served_model_name` は `inventory/group_vars/all/vars.yml` が role defaults を上書きするため、両方のファイルを確認する。

| 変数 | ファイル | 値 |
|------|----------|----|
| `vllm_image_digest` | `roles/vllm/defaults/main.yml` | `sha256:690e6f539ad5745f0637f6eb0aff180733778e80c3a15fbed66952b131456aa2`（2027-01-01 時点の稼働 image。`latest` には戻さない） |
| `vllm_model` | `inventory/group_vars/all/vars.yml`（と defaults） | `/models/Qwen3.5-122B-A10B-NVFP4` |
| `vllm_served_model_name` | `inventory/group_vars/all/vars.yml`（と defaults） | `qwen3.5-122b-a10b-nvfp4` |
| `vllm_model_dir` | `roles/vllm/defaults/main.yml` | `Qwen3.5-122B-A10B-NVFP4` |
| `vllm_gpu_memory_utilization` | `roles/vllm/defaults/main.yml` | `"0.90"` |
| `vllm_max_num_seqs` | `roles/vllm/defaults/main.yml` | `4` |

n-gram offload 用の env（`VLLM_PLE_*`）、`--distributed-executor-backend mp`、`/dev/shm` は旧 image での挙動を検証していないため、切り戻し時は `roles/vllm/templates/vllm-deployment.yml.j2` から外す。

## 再起動待ち・NVIDIA ドライバ不一致の通知

unattended-upgrades は有効のまま、再起動が必要な状態を Discord へ通知する。
`llm-homelab-host-status.timer` が 5 分毎に `llm_homelab_reboot_required` と
`llm_homelab_nvidia_driver_mismatch` を textfile collector へ書き出し、Alertmanager が `notify: discord` のアラートを Discord に送る。
解消すると resolved 通知が届き、発火中は 24 時間毎に再通知される。

| アラート | 条件 | 重要度 | 対応 |
|---------|------|--------|------|
| `NvidiaDriverMismatch` | ロード中カーネルモジュールとインストール済みモジュール/ユーザースペースのバージョン不一致が 5 分継続 | critical | vLLM の新規 Pod が NVML を初期化できない。早めに再起動を計画する |
| `NodeRebootRequired` | `/var/run/reboot-required` が 1 時間継続 | warning | 都合の良いタイミングで再起動する |
| `HostStatusMetricsMissing` | メトリクス欠落、または textfile が 30 分以上更新されない状態が 15 分継続 | warning | timer / スクリプトを確認する |

### 通知を受けたときの対応

```bash
# 不一致の確認（"Driver/library version mismatch" が出れば再起動が必要）
nvidia-smi
cat /proc/driver/nvidia/version
modinfo -F version nvidia
cat /var/run/reboot-required.pkgs

# 推論を止めてよいタイミングで再起動する
sudo reboot
```

再起動後、vLLM Pod が Ready になり、アラートの resolved 通知が届くことを確認する。

`HostStatusMetricsMissing` の場合:

```bash
systemctl status llm-homelab-host-status.timer llm-homelab-host-status.service
journalctl -u llm-homelab-host-status.service -n 50
cat /var/lib/node_exporter/textfile_collector/llm_homelab_host_status.prom
```

### Webhook の登録・ローテーション

1. Discord のチャンネル設定 → 連携サービス → ウェブフック で URL を発行する（ローテーション時は旧 Webhook を削除する）。
2. `sops secrets/infra.sops.yml` で `discord_webhook_url` を登録・更新する。URL をシェル履歴やログに残さない。
3. `ansible-playbook playbooks/08-prometheus.yml` を実行して、Alertmanager の設定 Secret `alertmanager-llm-homelab-config` を更新する。
   Operator と config-reloader が変更を検知して Alertmanager の設定を再読み込みするため、再起動は不要（反映まで数分かかることがある）。

### テスト通知

`amtool` で `notify=discord` を付けたテストアラートを送り、Discord に届くことを確認する。

```bash
sudo k3s kubectl -n monitoring exec statefulset/alertmanager-kube-prometheus-stack-alertmanager -c alertmanager -- \
  amtool alert add DiscordTest notify=discord severity=info \
  --annotation=summary="Discord 通知テスト" \
  --end="$(date -u -d '+5 min' +%Y-%m-%dT%H:%M:%SZ)" \
  --alertmanager.url=http://localhost:9093
```

`Watchdog` など `notify: discord` を持たないアラートは Discord に送られないことも合わせて確認する。

## 緊急対応

サーバーが応答しない場合:

1. Tailscale経由でSSH接続を試す。Tailscale 自体がつながらない場合は「Tailscale 接続の復旧」を参照する。LAN IP を変更した直後なら「LAN IP の変更」も確認する。
2. ダメなら実家に物理アクセスを依頼する。
3. 復旧後、`ansible-playbook playbooks/site.yml`で再構築できる状態を維持する。

## Tailscale 接続の復旧

### 前提: llm01 は key expiry を無効化する

Tailscale のノードキーは既定で 180 日で期限切れになる。llm01 は長期停止がありうるため、停止中に期限が切れると起動後に `NeedsLogin` のままリモートアクセスできなくなる。

- Tailscale 管理画面の Machines で llm01 の「…」→ **Disable key expiry** を設定する。
- 新規登録・再登録した場合も、登録直後に同じ設定を行う。
- 確認: `tailscale status --json` の `Self.KeyExpiry` が空（`null`）であること。

```bash
ssh llm01 'tailscale status --json | python3 -c "import json,sys;d=json.load(sys.stdin);print(d[\"BackendState\"], d[\"Self\"].get(\"KeyExpiry\"))"'
```

### 切り分け

LAN 経由で llm01 に SSH し、状態とログを確認する。

```bash
tailscale status
sudo journalctl -u tailscaled -b --no-pager | grep -E "nodeKeyExpired|invalid key|NeedsLogin"
```

| ログ / 状態 | 原因 |
|-------------|------|
| `nodeKeyExpired=true` / `server reports new node key ... has expired` | ノードキーの期限切れ |
| `invalid key: API key does not exist` | SOPS の `tailscale_auth_key` が失効・削除済み |
| `NeedsLogin` のみ（上記なし） | 未ログイン。auth key で再認証する |

起動直後の `network is unreachable` などはネットワーク初期化中の一時エラーで、通常は原因ではない。

### 復旧手順

1. Tailscale 管理画面で auth key を発行する（Reusable: off、Ephemeral: **off**、Expiration は短くてよい）。
2. Mac（age 秘密鍵がある環境）で SOPS の値を更新し、feature ブランチでコミットする。

   ```bash
   sops secrets/infra.sops.yml   # tailscale_auth_key を差し替える
   ```

3. playbook を再実行する。

   ```bash
   ansible-playbook -i inventory/hosts.yml playbooks/07-tailscale.yml
   ```

4. `tailscale status` が `Running` になったことを確認する。
5. 管理画面で llm01 の **Disable key expiry** を設定し、重複したマシン（`llm01-1` など）があれば古い方を削除する。

auth key を使わず一時的に復旧する場合は、`ssh -t llm01 sudo tailscale up` で表示される URL をブラウザで開いて認証する。この場合も SOPS の auth key は別途ローテーションしておく。

## LAN IP の変更

固定 IP は Phase 0 の手動設定（`/etc/netplan/00-installer-config.yaml`）で、Ansible では管理しない。IP を変更した場合、k3s は起動時に検出したノード IP を保持しているため、次の手順で追従させる。

### 症状

- `sudo k3s kubectl get nodes -o wide` の INTERNAL-IP が旧 IP のまま。
- `hostNetwork` を使う Pod（Open WebUI など）の readiness probe が旧 IP に対して `no route to host` で失敗する。
- `systemctl restart k3s` すると、次のエラーで起動と停止を繰り返す。

  ```
  failed to start networking: unable to initialize network policy controller: error getting node subnet: failed to find interface with specified node ip
  ```

  network policy controller が API 上の Node に残った旧 IP を参照するため。kubelet が Node のアドレスを更新する前に k3s が落ちるので、自然には回復しない。

### 手順

1. network policy controller を一時的に無効化して k3s を起動する。

   ```bash
   sudo mkdir -p /etc/rancher/k3s/config.yaml.d
   echo "disable-network-policy: true" | sudo tee /etc/rancher/k3s/config.yaml.d/99-lan-ip-change-temp.yaml
   sudo systemctl restart k3s
   ```

2. Node の INTERNAL-IP が新しい IP に更新されたことを確認する。

   ```bash
   sudo k3s kubectl get nodes -o wide
   ```

3. 一時設定を削除し、元の設定で k3s を再起動する。

   ```bash
   sudo rm /etc/rancher/k3s/config.yaml.d/99-lan-ip-change-temp.yaml
   sudo rmdir /etc/rancher/k3s/config.yaml.d
   sudo systemctl restart k3s
   ```

4. `journalctl -u k3s` に `failed to find interface` が出ていないこと、Open WebUI が Ready になり `http://<新しい LAN IP>:8080/health` が 200 を返すことを確認する。

k3s の再起動中は k3s の API が使えない。稼働中のコンテナは止まらないが、再起動で落ちた Pod は k3s が戻るまで復旧しない。

あわせて、LAN の CIDR を前提にしている設定（Cloudflare WARP の `warp_private_network_cidr`、`dotfiles/.ssh/config` の `Hostname`）も見直す。
