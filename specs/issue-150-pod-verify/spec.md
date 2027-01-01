# Spec: issue-150-pod-verify

- Tier: 1
- Status: frozen
- Issue: #150

## Intent

`roles/open_webui` と `roles/prometheus` の Pod 検証と Pod 名の取得は
`kubectl get pod -l ... -o jsonpath='{.items[0]...}'` で一覧の先頭の Pod だけを見る。
古い ReplicaSet の `Failed` Pod などが残っていると、新しい Pod が Ready でも検証が失敗したり、
残骸の Pod に `exec` して失敗したりする（#147 で vLLM に起きたのと同じ問題）。

Pod の一覧順に依存せず、ワークロード（Deployment / StatefulSet）の現在の状態で検証する。

## Approaches

- 採用: #147 と同じ方針。検証は Deployment / StatefulSet の `.status.readyReplicas` が `1` であることを見る。
  `exec` は `deployment/<name>` / `statefulset/<name>` を指定し、Pod の選択を kubectl に任せる
  （kubectl は実行中の Pod を優先して選ぶ）。
- 不採用: `--field-selector=status.phase=Running` で Pod を探す。Running でも Ready でない Pod を成功扱いにしうる。
- 不採用: 検証前に残骸 Pod を自動削除する。検証タスクが状態を変更することになる。

## Acceptance Criteria

1. `roles/open_webui/tasks/main.yml` と `roles/prometheus/tasks/main.yml` に `items[0]` が残っていない。
2. Open WebUI の Pod 検証は Deployment `{{ open_webui_app_name }}` の `readyReplicas` が `"1"` であることを検証する。
3. Prometheus の Pod 検証は StatefulSet `prometheus-kube-prometheus-stack-prometheus`、Grafana の Pod 検証は
   Deployment `kube-prometheus-stack-grafana` の `readyReplicas` が `"1"` であることを検証する。
4. Open WebUI の Ollama 疎通確認は `deployment/{{ open_webui_app_name }}` に、Prometheus の scrape 確認（node-exporter、
   dcgm-exporter）は `statefulset/prometheus-kube-prometheus-stack-prometheus` に `exec` する。
5. 変更した検証タスクは `changed_when: false` で、状態を変更しない。
6. AC1〜5 の静的テストを追加し、`uvx pytest -q`、yamllint、ansible-lint（新規違反なし）が pass する。
7. （実機）llm01 で `playbooks/08-prometheus.yml` と `playbooks/21-open-webui.yml` が成功する。

## Non-goals

- 残骸 Pod の自動削除。
- 他 role の検証方法の変更。
- タスク名の変更（"Verify ... pod is Running" のまま）。
