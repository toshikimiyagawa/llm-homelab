# Qwen3.8-Flash-Next NVFP4 vLLM Migration Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Qwen3.5-122B-A10B-NVFP4 vLLM backend on `llm01` with `primitive-ai/Qwen3.8-Flash-Next-NVFP4`, offloading the n-gram embedding table to host RAM, while preserving Hermes agent tool calling.

**Architecture:** Keep the existing Ansible `vllm` role and hostPath model mount. Pin the special `vllm/vllm-openai:qwen38-flash-next` image by digest, add the n-gram CPU offload env/args and a memory-backed `/dev/shm`, lengthen readiness, and switch model path/name. Weights are downloaded by hand on `llm01` (not Ansible) with a one-off Pod that reuses the pinned image.

**Tech Stack:** Ansible role templates, k3s Kubernetes Deployment, vLLM OpenAI-compatible server, huggingface_hub, pytest static tests, yamllint, ansible-lint.

**Spec:** `specs/qwen38-flash-next-nvfp4/spec.md`

## Global Constraints

- Model repo `primitive-ai/Qwen3.8-Flash-Next-NVFP4`, revision `e1b0da67618c246d4eccc6dc4cc9f9a1c2f94355`, public / not gated (no HF token).
- Host path `/opt/models/Qwen3.8-Flash-Next-NVFP4`; container path `/models/Qwen3.8-Flash-Next-NVFP4`; served name `qwen3.8-flash-next-nvfp4`.
- Image `vllm/vllm-openai@sha256:fc120ece0a388cc0aa1caad4a9f1cd92113484ab7ec2fd0efadd62585be05bf8`. Never `latest`.
- Rollback image `vllm/vllm-openai@sha256:690e6f539ad5745f0637f6eb0aff180733778e80c3a15fbed66952b131456aa2`.
- `vllm_gpu_memory_utilization: "0.92"`, `vllm_max_model_len: 32768`, `vllm_max_num_seqs: 4`.
- Env `VLLM_PLE_CPU_OFFLOAD=1`, `VLLM_PLE_OFFLOAD_READY_TIMEOUT=1800`; arg `--distributed-executor-backend mp`.
- `/dev/shm`: `emptyDir` `medium: Memory`, `sizeLimit: 16Gi`.
- Readiness wait `initialDelaySeconds + periodSeconds * failureThreshold >= 2400`.
- Keep `--enable-auto-tool-choice`, `--reasoning-parser qwen3`, `--tool-call-parser qwen3_coder`, `enable_thinking: false`.
- Must NOT add `--quantization`, `--speculative-config`, `--limit-mm-per-prompt`, `--allowed-local-media-path`, `SYS_PTRACE`.
- Do not modify files under `specs/` during implementation. Secrets are not involved.

## Review Focus

- Host memory pressure while the ~95GB table loads: the play must not hide OOM; runtime check of `MemAvailable >= 8GiB` (Task 5).
- Partial / interrupted download: apply must not run against an incomplete model dir (Task 4 verifies file count and revision).
- Rollback reproducibility: docs must pin the previous digest, not `latest` (Task 3 test).
- Image drift: template must not fall back to a tag when the digest var is set (Task 1 test asserts `@sha256:` and no `:latest`).
- Long startup mistaken for failure: Ansible rollout wait (15 × (120s + 120s) ≈ 3600s) already exceeds 2400s; do not shorten it (Task 1 test pins `retries: 15`).

## File Structure

- `roles/vllm/defaults/main.yml`: image repository/digest, model dir, gpu util, context, concurrency.
- `inventory/group_vars/all/vars.yml`: model path / served name.
- `roles/vllm/templates/vllm-deployment.yml.j2`: image, env, args, shm volume, readiness probe.
- `tests/vllm/test_role.py`: vLLM role static contract (AC1–7).
- `.devcontainer/project-tools.yml`, `tests/opencode/test_devcontainer_config.py`: opencode default model (AC9).
- `docs/software-stack.md`, `docs/operations.md`: model notes, download, rollback, curl examples (AC8).

## Implementation Sequence

Follow `specs/qwen38-flash-next-nvfp4/tasks.md` in order. Tasks 1–3 are the code PR. Task 4 (download) may run before the PR is merged. Task 5 (apply) runs only after the PR is merged by the human and Task 4 succeeded.
