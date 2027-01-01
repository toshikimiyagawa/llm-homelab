"""
Static configuration tests for the vllm Ansible role.

Runtime acceptance criteria are verified by running the playbook against llm01.
These tests keep rollout and OpenAI-compatible server options checkable without
a live Kubernetes cluster.
"""
import re
from pathlib import Path


REPO_ROOT = Path(__file__).parents[2]
ROLE_ROOT = REPO_ROOT / "roles" / "vllm"
DEPLOYMENT_TMPL = ROLE_ROOT / "templates" / "vllm-deployment.yml.j2"
DEFAULTS = ROLE_ROOT / "defaults" / "main.yml"
TASKS = ROLE_ROOT / "tasks" / "main.yml"
GROUP_VARS = REPO_ROOT / "inventory" / "group_vars" / "all" / "vars.yml"
SOFTWARE_STACK_DOC = REPO_ROOT / "docs" / "software-stack.md"
OPERATIONS_DOC = REPO_ROOT / "docs" / "operations.md"


def test_deployment_uses_recreate_strategy_for_fixed_gpu():
    content = DEPLOYMENT_TMPL.read_text()
    assert "strategy:" in content
    assert "type: Recreate" in content


def test_deployment_enables_tool_call_options():
    content = DEPLOYMENT_TMPL.read_text()
    assert '"--enable-auto-tool-choice"' in content
    assert '"--reasoning-parser"' in content
    assert '"qwen3"' in content
    assert '"--default-chat-template-kwargs"' in content
    assert "enable_thinking" in content
    assert "false" in content
    assert '"--tool-call-parser"' in content
    assert '"qwen3_coder"' in content
    assert '"hermes"' not in content
    assert '"--quantization"' not in content
    assert "moe_wna16" not in content


def test_deployment_sets_max_model_len():
    content = DEPLOYMENT_TMPL.read_text()
    assert '"--max-model-len"' in content
    assert "vllm_max_model_len" in content


def test_deployment_caps_max_num_seqs_for_mamba_cache():
    content = DEPLOYMENT_TMPL.read_text()
    assert '"--max-num-seqs"' in content
    assert "vllm_max_num_seqs" in content


def test_runtime_limits():
    # Qwen3.8-Flash-Next-NVFP4: checkpoint-validated gpu util / context,
    # concurrency kept at 4 for the air-cooled 24/7 host.
    content = DEFAULTS.read_text()
    assert 'vllm_gpu_memory_utilization: "0.92"' in content
    assert "yarn" not in content
    assert "vllm_rope_scaling_dict" not in content
    seqs = re.search(r"^vllm_max_num_seqs:\s*(\d+)", content, re.MULTILINE)
    assert seqs and int(seqs.group(1)) == 4
    ctx = re.search(r"^vllm_max_model_len:\s*(\d+)", content, re.MULTILINE)
    assert ctx and int(ctx.group(1)) == 131072


def test_group_vars_serves_qwen38_flash_next_nvfp4():
    content = GROUP_VARS.read_text()
    assert "vllm_model: /models/Qwen3.8-Flash-Next-NVFP4" in content
    assert "vllm_served_model_name: qwen3.8-flash-next-nvfp4" in content


def test_default_model_dir_is_qwen38_flash_next_nvfp4():
    content = DEFAULTS.read_text()
    assert "vllm_model_dir: Qwen3.8-Flash-Next-NVFP4" in content


def test_image_is_pinned_by_digest():
    defaults = DEFAULTS.read_text()
    assert "vllm_image_repository: vllm/vllm-openai" in defaults
    assert (
        'vllm_image_digest: "sha256:'
        'fc120ece0a388cc0aa1caad4a9f1cd92113484ab7ec2fd0efadd62585be05bf8"'
    ) in defaults
    assert "vllm_image_tag" not in defaults
    assert "latest" not in defaults
    tmpl = DEPLOYMENT_TMPL.read_text()
    assert "@{{ vllm_image_digest }}" in tmpl
    assert "vllm/vllm-openai:{{" not in tmpl


def test_deployment_enables_ngram_cpu_offload():
    content = DEPLOYMENT_TMPL.read_text()
    assert "VLLM_PLE_CPU_OFFLOAD" in content
    assert "VLLM_PLE_OFFLOAD_READY_TIMEOUT" in content
    assert '"1800"' in content
    assert '"--distributed-executor-backend"' in content
    assert '"mp"' in content


def test_deployment_mounts_memory_backed_shm():
    content = DEPLOYMENT_TMPL.read_text()
    assert "mountPath: /dev/shm" in content
    assert "medium: Memory" in content
    assert "sizeLimit: 16Gi" in content


def test_readiness_waits_for_table_load():
    content = DEPLOYMENT_TMPL.read_text()
    probe = content[content.index("readinessProbe:"):]
    initial = int(re.search(r"initialDelaySeconds:\s*(\d+)", probe).group(1))
    period = int(re.search(r"periodSeconds:\s*(\d+)", probe).group(1))
    threshold = int(re.search(r"failureThreshold:\s*(\d+)", probe).group(1))
    assert initial + period * threshold >= 2400


def test_deployment_excludes_unapproved_options():
    content = DEPLOYMENT_TMPL.read_text()
    assert '"--quantization"' not in content
    assert "moe_wna16" not in content
    assert "--speculative-config" not in content
    assert "SYS_PTRACE" not in content


def test_rollout_wait_not_shortened():
    content = TASKS.read_text()
    assert "retries: 15" in content
    assert "delay: 120" in content


def test_tasks_do_not_modify_model_config_for_yarn():
    content = TASKS.read_text()
    assert "YaRN RoPE" not in content
    assert "vllm_rope_scaling_dict" not in content
    assert "slurp" not in content


def test_deployment_is_text_only_no_multimodal_flags():
    content = DEPLOYMENT_TMPL.read_text()
    assert "--limit-mm-per-prompt" not in content
    assert "--allowed-local-media-path" not in content


def test_software_stack_doc_reflects_qwen38_flash_next_nvfp4():
    content = SOFTWARE_STACK_DOC.read_text()
    assert "Qwen3.8-Flash-Next-NVFP4" in content
    assert "n-gram" in content
    assert "0.92" in content
    assert "sha256:fc120ece" in content
    assert "`vllm/vllm-openai:latest`" not in content


def test_operations_doc_curl_example_uses_qwen38():
    content = OPERATIONS_DOC.read_text()
    assert '"model":"qwen3.8-flash-next-nvfp4"' in content
    assert '"model":"qwen3.5-122b-a10b-nvfp4"' not in content
    assert "qwen3-32b" not in content


def test_operations_doc_has_download_and_rollback():
    content = OPERATIONS_DOC.read_text()
    assert "e1b0da67618c246d4eccc6dc4cc9f9a1c2f94355" in content
    assert (
        "sha256:690e6f539ad5745f0637f6eb0aff180733778e80c3a15fbed66952b131456aa2"
    ) in content


def test_api_verification_uses_service_endpoint_not_pod_tools():
    content = TASKS.read_text()
    assert "curl -fsS" in content
    assert "get service vllm" in content
    assert "kubectl -n {{ vllm_namespace }} exec" not in content
    assert "-- wget" not in content


def test_progress_deadline_covers_table_load():
    # Default progressDeadlineSeconds (600) makes `rollout status` fail fast
    # long before the 2400s readiness window ends.
    content = DEPLOYMENT_TMPL.read_text()
    match = re.search(r"progressDeadlineSeconds:\s*(\d+)", content)
    assert match, "Deployment must set progressDeadlineSeconds"
    assert int(match.group(1)) >= 3600


def test_rollback_doc_names_variable_files():
    content = OPERATIONS_DOC.read_text()
    rollback = content[content.index("### 切り戻し"):]
    assert "inventory/group_vars/all/vars.yml" in rollback
    assert "roles/vllm/defaults/main.yml" in rollback
    assert "害はない" not in rollback


def _pod_verify_task():
    content = TASKS.read_text()
    start = content.index("- name: Verify vLLM pod is Running")
    end = content.index("- name:", start + 1)
    return content[start:end]


def test_pod_verification_uses_deployment_ready_replicas():  # issue-147 AC1
    task = _pod_verify_task()
    assert "items[0]" not in task
    assert "get deployment vllm" in task
    assert "readyReplicas" in task


def test_pod_verification_fails_without_ready_replicas():  # issue-147 AC2
    task = _pod_verify_task()
    assert re.search(r"failed_when:.*stdout.*!= *['\"]1['\"]", task) or re.search(
        r"failed_when:.*stdout *\| *int *< *1", task
    )


def test_pod_verification_is_read_only():  # issue-147 AC3
    task = _pod_verify_task()
    assert "changed_when: false" in task
    assert "delete" not in task


def test_software_stack_doc_describes_131072_context():  # vllm-context-131072 AC3
    content = SOFTWARE_STACK_DOC.read_text()
    assert "131072" in content
    assert "context は 32K" not in content
    assert "40960" not in content
