# Tasks: Qwen3.8-Flash-Next NVFP4 vLLM migration

> 実装 agent は `spec.md` と `plan.md` を読み、この tasks を過不足なく実装する。`specs/` 配下は実装中に変更しない。
> 値は `plan.md` の Global Constraints を正とする。

## Task 1: vLLM role を Qwen3.8 + n-gram CPU offload に更新する

**Files**

- Modify: `tests/vllm/test_role.py`
- Modify: `roles/vllm/defaults/main.yml`
- Modify: `inventory/group_vars/all/vars.yml`
- Modify: `roles/vllm/templates/vllm-deployment.yml.j2`

**Interfaces**

- Produces: role 変数 `vllm_image_repository: vllm/vllm-openai`、`vllm_image_digest: "sha256:fc120ece…5bf8"`（完全値は Global Constraints）。`vllm_image_tag` は削除する。
- Template の image 行: `image: "{{ vllm_image_repository }}@{{ vllm_image_digest }}"`。

**Steps**

- [ ] Qwen3.5 向けテストを置き換え / 追加する（既存の Recreate、max_model_len 参照、yarn なし、マルチモーダルなし、service endpoint 検証のテストは残す）:
  - `test_group_vars_serves_qwen38_flash_next_nvfp4`: vars に `vllm_model: /models/Qwen3.8-Flash-Next-NVFP4` と `vllm_served_model_name: qwen3.8-flash-next-nvfp4`。
  - `test_default_model_dir_is_qwen38_flash_next_nvfp4`: defaults に `vllm_model_dir: Qwen3.8-Flash-Next-NVFP4`。
  - `test_image_is_pinned_by_digest`: defaults に `vllm_image_digest: "sha256:fc120ece0a388cc0aa1caad4a9f1cd92113484ab7ec2fd0efadd62585be05bf8"` と `vllm_image_repository: vllm/vllm-openai`、`vllm_image_tag` と `latest` が defaults にない、template に `@{{ vllm_image_digest }}` があり `:{{` がない。
  - `test_runtime_limits`: `vllm_gpu_memory_utilization: "0.92"`、`vllm_max_model_len: 32768`、`vllm_max_num_seqs: 4`（既存の 32768 / 4 テストはこれに統合してよい）。
  - `test_deployment_enables_ngram_cpu_offload`: template に `VLLM_PLE_CPU_OFFLOAD`、`"1"`、`VLLM_PLE_OFFLOAD_READY_TIMEOUT`、`"1800"`、`"--distributed-executor-backend"`、`"mp"`。
  - `test_deployment_mounts_memory_backed_shm`: template に `mountPath: /dev/shm`、`medium: Memory`、`sizeLimit: 16Gi`。
  - `test_readiness_waits_for_table_load`: template の readinessProbe から `initialDelaySeconds`、`periodSeconds`、`failureThreshold` を正規表現で取り、`initial + period * threshold >= 2400`。
  - `test_deployment_excludes_unapproved_options`: template に `"--quantization"`、`moe_wna16`、`--speculative-config`、`SYS_PTRACE` がない。既存 `test_deployment_enables_tool_call_options` は維持。
  - `test_rollout_wait_not_shortened`: tasks の rollout に `retries: 15` と `delay: 120`。
- [ ] `uvx pytest tests/vllm/test_role.py -q` を実行し、新テストが RED であることを確認する。
- [ ] defaults / vars / template を Global Constraints の値に更新する。readiness は `initialDelaySeconds: 300`、`periodSeconds: 30`、`failureThreshold: 70`（= 2400 秒）とする。shm は `volumes` に `name: dshm` の `emptyDir`、container に `mountPath: /dev/shm`。
- [ ] `uvx pytest tests/vllm/test_role.py -q` が GREEN。
- [ ] Commit: `feat(qwen38): vLLM role を Qwen3.8-Flash-Next NVFP4 に切り替える`

**Acceptance Criteria**: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7

## Task 2: opencode の既定 model を追従する

**Files**

- Modify: `tests/opencode/test_devcontainer_config.py`
- Modify: `.devcontainer/project-tools.yml`

**Steps**

- [ ] `test_default_model_points_to_qwen38_flash_next_nvfp4`: `config["model"] == "vllm/qwen3.8-flash-next-nvfp4"`。limit テストは models キー `qwen3.8-flash-next-nvfp4` で `{"context": 32768, "output": 8192}`。
- [ ] RED を確認 → `.devcontainer/project-tools.yml` の model / models キー / `name: "Qwen3.8-Flash-Next-NVFP4"` を更新 → GREEN。
- [ ] Commit: `feat(qwen38): opencode の既定 model を Qwen3.8 に追従する`

**Acceptance Criteria**: AC-9

## Task 3: docs を更新する

**Files**

- Modify: `tests/vllm/test_role.py`
- Modify: `docs/software-stack.md`
- Modify: `docs/operations.md`

**Steps**

- [ ] docs テストを置き換える:
  - `test_software_stack_doc_reflects_qwen38_flash_next_nvfp4`: `Qwen3.8-Flash-Next-NVFP4`、`n-gram`、`0.92`、`sha256:fc120ece` を含み、`Qwen3.5-122B-A10B-NVFP4` を現行モデルとして書かない（切り戻し節での言及は可なので、この assert は image 表の `vllm/vllm-openai:latest` がないことで代替する）。
  - `test_operations_doc_curl_example_uses_qwen38`: `"model":"qwen3.8-flash-next-nvfp4"` を含み、`"model":"qwen3.5-122b-a10b-nvfp4"` を含まない。
  - `test_operations_doc_has_download_and_rollback`: `e1b0da67618c246d4eccc6dc4cc9f9a1c2f94355` と `sha256:690e6f539ad5745f0637f6eb0aff180733778e80c3a15fbed66952b131456aa2` を含む。
- [ ] RED を確認 → docs を更新 → GREEN。
  - `docs/software-stack.md` の vLLM 表と本文: image digest 固定の理由（upstream は CPU offload 未対応、PR #53899）、n-gram table をホスト RAM に offload（約 89GiB）、`gpu_memory_utilization=0.92` の理由（checkpoint 検証値、発熱は同時処理量で決まる）、`max_num_seqs=4` 維持の理由（空冷）、thinking 既定無効。
  - `docs/operations.md`: curl 例 2 箇所を新 served name に更新。モデル取得手順（Task 4 のコマンド）と切り戻し手順（旧 digest と Qwen3.5 の変数値）を追記。
- [ ] Commit: `docs(qwen38): Qwen3.8-Flash-Next の運用手順を追記する`

**Acceptance Criteria**: AC-8

## Task 4: 検証と PR、モデル取得（llm01）

**Steps**

- [ ] `uvx pytest -q` が pass（AC-10）。
- [ ] `uvx yamllint roles/vllm/ inventory/group_vars/all/vars.yml` と `uvx --from ansible-lint ansible-lint roles/vllm/` が pass（AC-11）。
- [ ] sdd-reviewer で検証 → `.sdd/state.json` をリセット → PR（`sdd:tier-2`）を作成し CI pass を確認。マージは人間。
- [ ] モデル取得（PR マージ前に実施してよい）。llm01 で、固定 image を再利用した一回限りの Pod を `vllm` namespace に作る:
  - image: Global Constraints の新 digest、`restartPolicy: Never`、hostPath `/opt/models` を `/models` に **read-write** で mount、GPU は要求しない。
  - command: `python3 -c` で `huggingface_hub.snapshot_download(repo_id="primitive-ai/Qwen3.8-Flash-Next-NVFP4", revision="e1b0da67618c246d4eccc6dc4cc9f9a1c2f94355", local_dir="/models/Qwen3.8-Flash-Next-NVFP4")`。
  - 事前に `/opt` の空きが 250GB 以上あることを確認。完了後 Pod を削除する。
- [ ] 取得結果を検証（AC-12）: Pod が `Succeeded`、`/opt/models/Qwen3.8-Flash-Next-NVFP4` に `config.json` と `*.safetensors` があり、safetensors の数が HF API（`/api/models/primitive-ai/Qwen3.8-Flash-Next-NVFP4/revision/e1b0da6…`）の siblings と一致する。失敗時は STOP。

**Acceptance Criteria**: AC-10, AC-11, AC-12

## Task 5: 実機 apply と検証（PR マージ後）

**Steps**

- [ ] `main` を最新化し `ansible-playbook -i inventory/hosts.yml playbooks/09-vllm.yml` を実行。
- [ ] Pod が Running/Ready、`/v1/models` が `qwen3.8-flash-next-nvfp4` を返す（AC-13）。
- [ ] `docs/operations.md` の tool choice smoke request が `finish_reason=tool_calls` と `web_search` を返す（AC-14）。
- [ ] llm01 で `grep MemAvailable /proc/meminfo` が 8GiB 以上（AC-15）。`free -g`、`nvidia-smi` の VRAM / 温度も記録する。
- [ ] spec の STOP 条件に該当したら切り戻し手順を実行し、人間に報告する。
- [ ] `.sdd/tasks.json` の entry を `completed` にする。

**Acceptance Criteria**: AC-13, AC-14, AC-15
