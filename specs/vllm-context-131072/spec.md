# Spec: vllm-context-131072

- Tier: 1
- Status: frozen

## Intent

Hermes Agent は、会話を要約（圧縮）するモデルに 64K トークン以上のコンテキストを求める。
現在の vLLM は `vllm_max_model_len: 32768` なので、次のエラーで起動できない。

`Auxiliary compression model qwen3.8-flash-next-nvfp4 has a context window of 32,768 tokens, which is below the minimum 64,000 required by Hermes Agent.`

モデル（Qwen3.8-Flash-Next-NVFP4）は `max_position_embeddings: 262144` で、llm01 の現行設定でも
KV cache は 349,306 tokens 分ある（2027-01-01 の起動ログ）。VRAM 設定を変えずに上限を 131072 に上げる。

## Approaches

- 採用: `vllm_max_model_len` を 131072 にする（人間が 2027-01-01 に承認）。この長さいっぱいでも約 2.7 本を同時に処理でき、
  Hermes の圧縮しきい値（上限の 4 割）にも余裕がある。
- 不採用: 65536。Hermes の最小値ちょうどで余裕がない。
- 不採用: Hermes 側の `auxiliary.compression.context_length` で上限を偽る。32K を超える圧縮リクエストが vLLM に拒否される。

## Changes

- `roles/vllm/defaults/main.yml`: `vllm_max_model_len: 131072`。`vllm_gpu_memory_utilization` と `vllm_max_num_seqs` は変えない。
- `.devcontainer/project-tools.yml`: opencode の `limit.context` を 131072 にする（`output` は 8192 のまま）。
- `docs/software-stack.md`: context の記述を 128K（131072）にする。Open WebUI の `max_tokens` の説明に残る古い `max_model_len=40960` を直す。

## Acceptance Criteria

1. `roles/vllm/defaults/main.yml` の `vllm_max_model_len` が 131072 で、`vllm_gpu_memory_utilization: "0.92"` と `vllm_max_num_seqs: 4` は変わらない。
2. opencode 設定の `limit` が `{"context": 131072, "output": 8192}`。
3. docs が 131072 / 128K を説明し、`32K` と `40960` の記述が残っていない。
4. `uvx pytest -q`、yamllint、ansible-lint（新規違反なし）が pass する。
5. （実機）`ansible-playbook playbooks/09-vllm.yml` が成功し、`/v1/models` の `max_model_len` が 131072。
6. （実機）vLLM の起動ログで、KV cache が 131072 tokens の 1 リクエスト以上を収容できる（Maximum concurrency ≥ 1）。
7. （実機）MemAvailable が 8GiB 以上。

## Non-goals

- GPU メモリ使用率、同時実行数、モデルの変更。
- Hermes Agent の設定（リポジトリ外。適用後に必要なら人間と確認する）。
