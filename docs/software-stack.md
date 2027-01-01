# Software Stack

## OS

- Ubuntu 26.04 LTS
- Linux 7.0系
- Secure Bootは無効化

## コンテナ・オーケストレーション

- k3s v1.35.5+k3s1（シングルノード）
- containerd 2.2.3-k3s1（k3s標準ランタイム）
- NVIDIA Container Toolkit 1.19.1
- NVIDIA Device Plugin for Kubernetes 0.17.1

k3sは公式install scriptでsystemd serviceとして導入する。設定は`/etc/rancher/k3s/config.yaml`に置き、install scriptの一時引数に依存しない。K3sは起動時に`nvidia-container-runtime`を自動検出する。

NVIDIA Device Pluginはk3s Helm ControllerのHelmChart addonとして導入する。chartは`https://nvidia.github.io/k8s-device-plugin`を使い、`runtimeClassName: nvidia`、`nfd.enabled: false`を指定する。ノードにはchartの既定affinityに合わせて`nvidia.com/gpu.present=true`を付与する。

## NVIDIA

- 要求ドライバ: 575系open kernel module
- 実機導入結果: Ubuntu 26.04の`nvidia-driver-575-open`は`nvidia-driver-580-open`へ依存するため、実ドライバは580.159.03
- CUDA: 13.0（`nvidia-smi`表示）
- Blackwell世代のため、オープンソースカーネルモジュールを前提にする。

RTX Pro 6000装着後は、GPU UUIDをinventoryに記録する。

## 推論エンジン

| エンジン | GPU | 用途 |
|----------|-----|------|
| vLLM | RTX Pro 6000 | メイン推論、並列処理、OpenAI互換API |
| Ollama | GTX 1650 | 軽量モデル、ホットスワップ、4GB VRAM向け |

## 周辺サービス

- Open WebUI
- SearXNG
- Prometheus
- Grafana
- node-exporter
- Cloudflare WARP
- Tailscale
- Antec Flux Pro温度ディスプレイ

### vLLM

k3s Deployment として `vllm` namespace に導入する。

| 項目 | 設定値 |
|------|--------|
| image | `vllm/vllm-openai:qwen38-flash-next` を digest `sha256:fc120ece0a388cc0aa1caad4a9f1cd92113484ab7ec2fd0efadd62585be05bf8` で固定 |
| GPU | RTX Pro 6000（UUID: `GPU-079e606a-926e-e5d4-dcd3-6322c089ef8a`） |
| モデル | `Qwen3.8-Flash-Next-NVFP4`（`primitive-ai/Qwen3.8-Flash-Next-NVFP4`、MoE 125B/6B active + 51B n-gram embedding、NVFP4 4bit、テキスト専用）を `/opt/models` に手動配置。context は 128K（`max_model_len=131072`） |
| GPU メモリ | `gpu_memory_utilization=0.92`（VRAM 約 88.8GiB） |
| ホスト RAM | n-gram embedding table（BF16 約 95GB = 約 89GiB）を CPU offload |
| API | OpenAI 互換（`/v1/chat/completions`, `/v1/models`） |

Qwen3.8-Flash-Next は n-gram embedding table が 96GB VRAM に載らないため、
`VLLM_PLE_CPU_OFFLOAD=1` でホスト RAM に offload する。この機能は upstream vLLM
に未マージ（PR #53899）のため、vLLM 公式 Docker Hub の専用 tag
`qwen38-flash-next` を digest 固定で使う。`latest` は使わない。offload worker は
`--distributed-executor-backend mp` がないと起動せず hang するため必須。
table の読み込みに最大 1800 秒かかるため、`VLLM_PLE_OFFLOAD_READY_TIMEOUT=1800`
とし、readiness probe は 2400 秒待つ。worker 間 IPC 用に `/dev/shm` を
memory-backed `emptyDir`（`sizeLimit: 16Gi`）で mount する。

`gpu_memory_utilization` は checkpoint の検証値 `0.92` とする（以前の `0.90` では
VRAM が不足する）。GPU の発熱は VRAM 確保量ではなく同時処理量で決まるため、
空冷・エアコンなし・24 時間稼働の前提に合わせて `vllm_max_num_seqs=4` を維持する
（checkpoint の検証値は 36）。ホスト RAM は vLLM 以外を含めて約 101〜103GiB / 121GiB
を使う見込みで、余裕は小さい。

Hermes agent など OpenAI-compatible tool calling client から利用するため、
vLLM は `--enable-auto-tool-choice`、`--reasoning-parser qwen3`、
`--tool-call-parser qwen3_coder` を付けて起動する。さらに
`--default-chat-template-kwargs '{"enable_thinking": false}'` を指定し、検索
tool などを呼ぶ場面で reasoning のみを返して tool call しない挙動を避ける。
thinking が必要なクライアントはリクエスト単位の `chat_template_kwargs` で有効化する。
`hermes` parser は Qwen3.x の agentic tool calling では使わない。
MTP speculative decoding は未使用（安定稼働後の follow-up）。

モデル取得と切り戻しの手順は [operations.md](operations.md) の「vLLM モデル入れ替え」を参照する。

アクセス URL（要 Cloudflare WARP 接続）:

- API: `http://<llm01-lan-ip>:<vllm-port>/v1` または LAN 内向け reverse proxy の URL

Ansible での適用:

```bash
ansible-playbook playbooks/09-vllm.yml
```

### Open WebUI

Open WebUI は k3s Deployment として `open-webui` namespace に導入し、vLLM と Ollama のブラウザ UI として利用する。

| 項目 | 設定値 |
|------|--------|
| image | `ghcr.io/open-webui/open-webui:main` |
| URL | `http://<llm01-lan-ip>:8080`（Cloudflare WARP 経由） |
| 永続化 | `/opt/open-webui-data` を `/app/backend/data` に hostPath mount |
| vLLM 接続 | LAN 内向け vLLM URL (`OPENAI_API_BASE_URLS`) |
| Ollama 接続 | `http://llm01:11434` (`OLLAMA_BASE_URLS`) |

Open WebUI のユーザー、設定、SQLite データベースは `/opt/open-webui-data` に保持する。replica は hostPath とローカル state 前提のため 1 に固定する。

Ollama は認証なし API を外部公開しないため `127.0.0.1:11434` のみに bind する。Open WebUI pod は `hostNetwork: true` と `llm01 to 127.0.0.1` の hostAlias により、Ollama の bind 設定を変更せずに接続する。

Open WebUI の全体デフォルト推論パラメータは `DEFAULT_MODEL_PARAMS` で与え、`max_tokens` は `8192` に固定する。これは `vLLM` の `max_model_len=131072` を長い会話履歴で超えにくくするための初期値で、必要な場合は Open WebUI のモデルごとの設定で上書きする。

アクセス URL（要 Cloudflare WARP 接続）:

- UI: `http://<llm01-lan-ip>:8080`

Ansible での適用:

```bash
ansible-playbook playbooks/21-open-webui.yml
```

### Cloudflare WARP

Cloudflare WARP（Cloudflare One client）をリモートアクセスの主経路にする。Cloudflare 側は `infra/cloudflare/` の Terraform で管理し、既存 `llm01` Tunnel に `warp_private_network_cidr` を private network route として紐付ける。

| 項目 | 設定値 |
|------|--------|
| 主用途 | OS レベル接続（SSH / vLLM / Ollama / Open WebUI） |
| device enrollment | `allowed_email` の identity のみ許可 |
| Split Tunnel | Include: `warp_private_network_cidr` |
| 実環境 CIDR | `192.168.0.0/23`（local `terraform.tfvars` にのみ保存） |
| 注意 | 接続元 LAN と CIDR が重複すると経路衝突しうる |

確認:

```bash
warp-cli status
warp-cli settings
```

### Tailscale

公式 APT リポジトリ（`https://pkgs.tailscale.com/stable/ubuntu`）からインストールする。
`tailscaled.service` を systemd で管理し、再起動後も自動復帰する。
Cloudflare WARP 移行後も当面併存し、主経路ではなく切り戻しや緊急対応のための parallel path として残す。

| 項目 | 設定値 |
|------|--------|
| auth key 種別 | Reusable（SOPS 管理の `secrets/infra.sops.yml` に保存）|
| Tailscale SSH | 無効（通常 sshd を使用）|
| サブネットルーティング | 未設定（必要時に `tailscale_up_flags` で追加）|
| ACL ポリシー | Tailscale admin console で管理（Ansible 外）|

接続確認:

```bash
tailscale status
```

Ansible での適用:

```bash
ansible-playbook playbooks/07-tailscale.yml
```

### Prometheus / Grafana / node-exporter / DCGM Exporter

k3s HelmChart addon として `monitoring` namespace に導入する。

| コンポーネント | chart | namespace |
|--------------|-------|-----------|
| cert-manager | jetstack/cert-manager v1.16.x | cert-manager |
| kube-prometheus-stack | prometheus-community/kube-prometheus-stack v68.x | monitoring |
| DCGM Exporter | nvidia/dcgm-exporter v3.3.x | monitoring |

アクセス URL（要 Cloudflare WARP 接続）:

- Grafana: `http://<llm01-lan-ip>:<grafana-port>`
- Prometheus: `http://<llm01-lan-ip>:<prometheus-port>`

TLS 証明書は cert-manager が Let's Encrypt DNS01 チャレンジ（Cloudflare）で自動取得する。

Alertmanager も kube-prometheus-stack で有効化し、`notify: discord` ラベルを持つアラートだけを Discord Webhook へ通知する（それ以外は `"null"` receiver に捨てる）。
Alertmanager の設定ファイルは chart の values ではなく、Ansible が作る Secret `alertmanager-llm-homelab-config` で渡す
（`alertmanagerSpec.useExistingSecret`）。Webhook URL を HelmChart の values に残さないためと、
chart 68.4.0 の Prometheus Operator（v0.79.2）が Discord の URL をファイルから読む設定に対応していないため。
ホスト状態（再起動待ち・NVIDIA ドライバ不一致）は systemd timer（`llm-homelab-host-status.timer`、5 分毎）が
node-exporter の textfile collector（`/var/lib/node_exporter/textfile_collector`）へ書き出し、PrometheusRule `llm-homelab-host` で評価する。
運用手順は [operations.md](operations.md) の「再起動待ち・NVIDIA ドライバ不一致の通知」を参照。

Ansible での適用:

```bash
ansible-playbook playbooks/08-prometheus.yml
```

Antec Flux Pro の温度表示は Linux ネイティブ実装として
`nishtahir/antec-flux-pro-display` を採用する。
`af-pro-display` systemd service により、CPU+GPU 温度を起動時から継続表示する。

## 外部AI連携

ローカルLLMをメインにし、必要時のみクラウドAPIを呼ぶ。

```text
ローカルLLM (Qwen3.8-Flash-Next-NVFP4 on RTX Pro 6000)
├── ローカルで完結する処理
├── Web検索 -> Gemini API
└── 複雑な推論 -> Anthropic API
```

Anthropic連携はAPIキー利用を基本にする。サブスクの自動化利用は避ける。
