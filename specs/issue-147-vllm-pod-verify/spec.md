# Spec: issue-147-vllm-pod-verify

- Tier: 1
- Status: frozen
- Issue: #147

## Intent

`roles/vllm/tasks/main.yml` の "Verify vLLM pod is Running" は
`kubectl get pod -l app=vllm -o jsonpath='{.items[0].status.phase}'` で先頭の Pod だけを見る。
古い ReplicaSet の `Failed` Pod が残っていると、新しい Pod が Ready でも playbook が失敗する
（2027-01-01 の Qwen3.8 移行時に発生）。

Pod の一覧順に依存せず、Deployment の現在の状態で検証する。

## Approaches

- 採用: Deployment の `.status.readyReplicas` が `.spec.replicas`（1）と一致することを検証する。
  Deployment は現在の ReplicaSet だけを数えるため、残骸 Pod の影響を受けない。
- 不採用: `--field-selector=status.phase=Running` で Running Pod を探す。Running でも Ready でない
  Pod を成功扱いにしうる。
- 不採用: 検証前に Failed Pod を自動削除する。検証タスクが状態を変更することになり、調査用の残骸も消える。

## Acceptance Criteria

1. vLLM role の Pod 検証タスクは `items[0]` を使わず、Deployment `vllm` の `readyReplicas` を検証する。
2. `readyReplicas` が未設定（Ready な Pod が 0）のときは失敗する。
3. 検証タスクは `changed_when: false` で、状態を変更しない。
4. AC1〜3 の静的テストを `tests/vllm/test_role.py` に追加し、パスする。
5. （実機）llm01 で `ansible-playbook playbooks/09-vllm.yml` が成功する。

## Non-goals

- `roles/open_webui`、`roles/prometheus` の同種の `items[0]` 検証の修正（別 issue）。
- 残骸 Pod の自動削除。

## Verification

- `uvx pytest -q`
- `uvx yamllint roles/vllm/`、`uvx --from ansible-lint ansible-lint roles/vllm/`
- 実機: `ansible-playbook -i inventory/hosts.yml playbooks/09-vllm.yml`（AC5）
