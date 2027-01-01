# Spec: Qwen3.8-Flash-Next NVFP4 vLLM migration

**Status**: frozen
**Tier**: 2
**Created**: 2027-01-01

## 目的

`llm01` のメイン vLLM モデルを `Qwen3.5-122B-A10B-NVFP4` から、より高性能な
`Qwen3.8-Flash-Next`（MoE 125B 総パラメータ / 6B active、+51B n-gram embedding）の
4bit 量子化 checkpoint へ入れ替える。人間の動機は「高性能なモデルを使ってみたい」。

RTX Pro 6000 Blackwell 96GB 1 枚 + ホスト RAM 128GB（OS から 121GiB）で動かす。
n-gram embedding table（BF16 約 95GB）は GPU に載らないため、ホスト RAM に CPU offload する。

## 決定事項（人間が決定）

- **checkpoint**: `primitive-ai/Qwen3.8-Flash-Next-NVFP4`、revision `e1b0da67618c246d4eccc6dc4cc9f9a1c2f94355` に固定。
  RTX PRO 6000 1 枚での serve 手順が公開されており、tool calling は `qwen3_coder` で検証済み。
- **image**: vLLM 公式 Docker Hub の `vllm/vllm-openai:qwen38-flash-next` を digest
  `sha256:fc120ece0a388cc0aa1caad4a9f1cd92113484ab7ec2fd0efadd62585be05bf8` で固定する。
  upstream vLLM は n-gram CPU offload（PR #53899）が未マージのため `latest` は使えない。
- **`gpu_memory_utilization`**: `0.90` → `0.92` に引き上げる（checkpoint の検証値）。
  既存の「空冷優先のため引き上げない」方針からの変更であり、人間が承認済み。
  GPU 発熱は同時処理量で決まり、VRAM 確保量 +約 2GB では直接増えない、という判断による。
- **thinking**: `enable_thinking: false` を既定のまま維持する（Hermes agent の tool calling 互換、#134）。
  必要なクライアントはリクエスト単位の `chat_template_kwargs` で有効化する。
- **`max_num_seqs`**: `4` を維持する。checkpoint の検証値は `36` だが、GPU 発熱は同時処理量で決まり、
  空冷・エアコンなし・24 時間稼働の前提と合わないため。利用者は少数（Hermes agent / Open WebUI）。
  引き上げは温度確認つきの follow-up とする。
- **モデル取得**: エージェントが llm01 上で手動実行する（Ansible 化はしない）。手順は tasks に記録する。
  repo は public かつ非 gated（2027-01-01 に HF API で `gated: false` を確認）のため、Hugging Face token は不要。

## スコープ

### 含む

- vLLM の model path / served model name / image / docs / tests を新モデルに変更する。
- n-gram CPU offload に必要な設定を Deployment に追加する:
  - env `VLLM_PLE_CPU_OFFLOAD=1`、`VLLM_PLE_OFFLOAD_READY_TIMEOUT=1800`
  - arg `--distributed-executor-backend mp`（無いと offload worker が起動せず hang する）
  - Docker の `--ipc=host` 相当として、`/dev/shm` に memory medium の `emptyDir` を `sizeLimit: 16Gi` で mount する
    （worker 間 IPC 用。n-gram table は vLLM プロセスのメモリに載る想定で、shm 上限で無制限に膨らむのを防ぐ。builder 判断）。
- readiness probe を、95GB table の読み込み（最大 1800 秒）を待てる長さにする。
- `--enable-auto-tool-choice`、`--reasoning-parser qwen3`、`--tool-call-parser qwen3_coder`、
  `--default-chat-template-kwargs '{"enable_thinking": false}'` を維持する。
- `vllm_max_model_len` は `32768`（checkpoint の検証値）とする。
- `vllm_max_num_seqs` は `4` を維持する（決定事項参照）。
- opencode の既定 model を追従する（context `32768` / output `8192` は維持）。
- llm01 へのモデル取得（`/opt/models/Qwen3.8-Flash-Next-NVFP4`）と実機 apply・検証。

### 含まない

- MTP speculative decoding（`--speculative-config`）。hang や tool calling の不具合報告があるため、安定稼働後の follow-up とする。
- NVIDIA `nvidia/Qwen3.8-Flash-Next-FP4-Local` への切り替え（案A）。follow-up 候補。
- 量子化 n-gram table（`primitive-ai/Qwen3.8-Flash-Next-PLE-quant`）やディスク offload（draft PR #54070）。
- マルチモーダル入力の有効化（テキスト専用のまま）。
- context 長の拡張（未マージの `vllm-context-65536` ブランチの内容はこの spec で上書きされる）。
- モデル取得の Ansible 化。旧モデルディレクトリの削除。
- `SYS_PTRACE` capability の付与（必要になった場合は STOP 条件）。

## 設計

host 側 `/opt/models/Qwen3.8-Flash-Next-NVFP4` にモデルを置き、既存の hostPath mount で container の
`/models/Qwen3.8-Flash-Next-NVFP4` として渡す。served model name は `qwen3.8-flash-next-nvfp4`。
pre-quantized checkpoint なので `--quantization` は付けない。

image は tag ではなく digest 固定（`vllm/vllm-openai@sha256:...`）とし、role 変数で管理する。
Qwen3.5 のモデルディレクトリは残し、role 変数を戻せば切り戻せるようにする。

メモリ見積もり（2027-01-01 実測ベース）: vLLM 以外 約 5〜7GiB、新 vLLM プロセス 約 7GiB、
n-gram table 約 89GiB、合計 約 101〜103GiB / 121GiB。残り約 18〜20GiB で、余裕は小さい。

## 受け入れ基準

1. `inventory/group_vars/all/vars.yml` と `roles/vllm/defaults/main.yml` が
   `/models/Qwen3.8-Flash-Next-NVFP4` と `qwen3.8-flash-next-nvfp4` を使い、
   `vllm_model_dir` が `Qwen3.8-Flash-Next-NVFP4` である。
2. Deployment の image が `vllm/vllm-openai@sha256:fc120ece0a388cc0aa1caad4a9f1cd92113484ab7ec2fd0efadd62585be05bf8` に解決される（tag `latest` を使わない）。
3. `vllm_gpu_memory_utilization` が `"0.92"`、`vllm_max_model_len` が `32768`、`vllm_max_num_seqs` が `4` である。
4. Deployment に env `VLLM_PLE_CPU_OFFLOAD=1` と `VLLM_PLE_OFFLOAD_READY_TIMEOUT=1800`、
   arg `--distributed-executor-backend mp` がある。
5. Deployment が `/dev/shm` に `emptyDir`（`medium: Memory`、`sizeLimit: 16Gi`）を mount する。
6. readiness probe の待ち時間（`initialDelaySeconds + periodSeconds * failureThreshold`）が 2400 秒以上である。
7. Deployment は AC 既存の tool calling 設定（`--enable-auto-tool-choice`、`--reasoning-parser qwen3`、
   `enable_thinking: false`、`--tool-call-parser qwen3_coder`）を維持し、`--quantization`、
   `--speculative-config`、`--limit-mm-per-prompt`、`--allowed-local-media-path`、`SYS_PTRACE` を含まない。
8. docs（`docs/software-stack.md`、`docs/operations.md`）が Qwen3.8-Flash-Next-NVFP4、n-gram CPU offload、
   image の digest 固定、`gpu_memory_utilization=0.92` の理由、モデル取得手順、切り戻し手順を説明し、
   curl 例が `qwen3.8-flash-next-nvfp4` を使う。
9. opencode config の既定 model が `vllm/qwen3.8-flash-next-nvfp4`、limit が context `32768` / output `8192`。
10. `uvx pytest -q` が pass する。
11. `yamllint` と `ansible-lint` が `roles/vllm/` と `inventory/group_vars/all/vars.yml` で pass する。
12. （実機）apply 前に `/opt/models/Qwen3.8-Flash-Next-NVFP4` に revision `e1b0da6` のモデルが揃っている。
13. （実機）apply 後、vLLM Pod が Running/Ready になり、`/v1/models` が `qwen3.8-flash-next-nvfp4` を返す。
14. （実機）tool choice smoke request が `finish_reason=tool_calls` と `web_search` tool call を返す。
15. （実機）稼働中のホストメモリの available が 8GiB 以上残る。

## STOP 条件

次の場合は apply を中止または切り戻し、人間に報告する:

- モデル取得が失敗する、または `/opt` の空きが不足する。
- Pod が `pidfd_getfd` の権限エラーで起動しない（`SYS_PTRACE` 付与は人間の判断が必要）。
- OOM、または available が 8GiB を下回る。
- readiness が 2400 秒以内に Ready にならない、CUDA graph capture が失敗する。
- tool calling smoke が失敗する。

切り戻し: role 変数（model / served name / image / gpu util / max_num_seqs）を Qwen3.5 の値に戻して
`playbooks/09-vllm.yml` を再実行する。image は再現性のため、2027-01-01 時点で llm01 が実行している
`vllm/vllm-openai@sha256:690e6f539ad5745f0637f6eb0aff180733778e80c3a15fbed66952b131456aa2` に戻す（`latest` には戻さない）。
この digest を docs の切り戻し手順に記載する。

## 参考

- https://huggingface.co/Qwen/Qwen3.8-Flash-Next
- https://huggingface.co/primitive-ai/Qwen3.8-Flash-Next-NVFP4
- https://hub.docker.com/r/vllm/vllm-openai/tags （`qwen38-flash-next`）
- vLLM PR #53896（architecture、merged）、#53899（CPU offload、open）
