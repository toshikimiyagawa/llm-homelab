# Spec: issue-140-tailscale-up-error

- Tier: 1
- Status: frozen
- Issue: #140

## Intent

`roles/tailscale/tasks/main.yml` の "Connect to Tailscale network" タスクは auth key を
コマンドラインに渡すため `no_log: true` になっており、`tailscale up` が失敗すると
エラー内容が `censored` になって原因が分からない。2027-01-01 の復旧時は
`invalid key: API key does not exist` を確認するために llm01 に入って
`tailscale status` / journal を見る必要があった。

auth key を一切ログに出さない方針（CLAUDE.md「シークレットを扱うタスクは必ず
`no_log: true`」）を維持したまま、失敗理由を playbook の出力に表示する。

## Approaches

- 採用: `tailscale up` タスクは `no_log: true` のまま失敗を握りつぶさず記録し
  （`failed_when: false` + `register`）、失敗時のみ後続タスクで `tailscale status`
  の health メッセージ（auth key を含まない）を表示して明示的に失敗させる。
- 不採用: auth key を `--auth-key=file:<path>` で一時ファイル経由にして `no_log` を外す。
  secret を扱うタスクから `no_log` を外すことになり CLAUDE.md と矛盾し、一時的にでも
  ディスクへ secret を書くため。

## Acceptance Criteria

1. "Connect to Tailscale network" タスクは引き続き `no_log: true` を持ち、
   結果を `register` し、`failed_when: false` で失敗時もその場では止まらない。
2. `tailscale up` が失敗した場合（`rc != 0`）、`no_log` を持たない後続タスクが
   `tailscale status` を実行し、その出力（health メッセージ）を含むメッセージで
   playbook を失敗させる。後続タスクのコマンドは `tailscale_auth_key` を参照しない。
3. `tailscale up` が実行されなかった場合（既に `Running`）および成功した場合、
   後続の診断・失敗タスクは実行されない（`when` 条件で制御）。
4. AC1〜3 を検証する静的テストを `tests/tailscale/test_role.py` に追加し、パスする。
5. （実機・テスト対象外）llm01 で `ansible-playbook playbooks/07-tailscale.yml` が
   既に `Running` の状態で成功し、changed にならない。

## Non-goals

- auth key の渡し方（コマンドライン引数）の変更。
- `tailscale up` の成功時の挙動・フラグの変更。
- Tailscale 以外の role の `no_log` 方針の変更。

## Verification

- `uv run --with pytest pytest -q tests/tailscale tests/secrets`
- `yamllint roles/tailscale/`
- `ansible-lint roles/tailscale/`
- 実機: `ansible-playbook -i inventory/hosts.yml playbooks/07-tailscale.yml`（AC5）
