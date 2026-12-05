# 七仓接口目录（生成物，禁止手改）

> 由 `tools/export_interfaces.py --write` 从各仓 `--help` 导出；
> 兼容规则：新增子命令/选项 = 兼容；删除/重命名 = 破坏（--check exit 1）。

## govrule

入口：`-m govrule --help`；子命令 24 个

| 子命令 | 选项 | 子子命令 |
|---|---|---|
| `baseline-write` | --allow-empty --allow-growth --ci --hostname --out --platform --range --reason --rev --root --rules | - |
| `check` | --json --rules | - |
| `conformance` | --json --platform --ref-cmd --ref-map --ref-timeout --rules --suite | - |
| `dual-run` | --hostname --include-experimental --json --only --root --rules | - |
| `evidence-v2` | --json --only --pack --root --rules | - |
| `exposure` | --allow-partial --deprecate-n --fleet --include-experimental --min-examined --min-hits --platform --root --rules --timeout | - |
| `flow` | --json --out --reason --receipts-dir --runs-dir | - |
| `identity` | --at --ca-index --cafile --chain --check-chain --dir --expect-purpose --init-purpose --name --purpose --record --records-dir --strict --token --trust | - |
| `kb` | --budget --include-deprecated --index --json --query --root --walk --walk-dirs | - |
| `ledger` | --cases --json --ledger --min-valid-rate --recent --require --require-per-rule --rules --show | - |
| `list` | --rules | - |
| `map` | --map --rules | - |
| `order` | --dir --event --id --json --note --receipt --receipt-dir --title --type | - |
| `probe` | --cases --gate-prefix --json --only --python --rules-root --strict | - |
| `receipt` | - | consume-verify list record verify |
| `release` | - | audit yank-recipe |
| `run` | --allow-exec --baseline --ci --format --hostname --identity-dir --include-experimental --json --material --max-findings --order-id --parent-run-id --pass-on-stale --platform --produce --quiet --range --reason --record-dir --reused --rev --root --rule --rules --sign | - |
| `run-list` | --dir --json | - |
| `selftest` | --cases --json --no-require-all --require-all --rules-root | - |
| `shadow` | --by-rule --hostname --ledger --max-retries --need-rules --negative-control --note --platform --quartet --range --reference-cmd --reference-regex --require --retry --rev --root --rule --rules --timeout --timeout-category --timeout-window-days --verbose | - |
| `smoke` | --manifest --platform --rules | - |
| `timestamp` | - | request verify |
| `token` | - | compute resolve verify |
| `triage` | --fleet --next --platform --root --rule --rules | - |

## agent

入口：`-m agent --help`；子命令 20 个

| 子命令 | 选项 | 子子命令 |
|---|---|---|
| `ai` | --json --model --timeout --token --url | - |
| `audit` | --ca-review-days --freshness-days --json --legacy --limit --record --trust | - |
| `brief` | --budget --json --topic | - |
| `capabilities` | --check --group --json --refresh-fingerprints | - |
| `cdp` | --args-json --effect --host --json --method --port --reason --target-id --timeout --write | - |
| `check` | --json | - |
| `doctor` | --json --repo | - |
| `entry` | --list --repo | - |
| `facts` | --json --strict | - |
| `flow` | --json --no-fetch --quick --with-platform | - |
| `guide` | --full --scope | - |
| `hosts` | --json | - |
| `kb` | --budget --json --query | - |
| `ledger` | --all --commit --dry-run --host --json --ledger --max --month --source --today | - |
| `rollout` | --config --json --new-divergence --ref-unavailable --rule --void-rate | - |
| `status` | --json | - |
| `task` | --decision --fail --id --json --lease --ok --plan --reason --result --root --step | - |
| `tool` | --approval --args --config --confirm --dry-run --json --plan | - |
| `verify` | - | - |
| `wiring` | --json | - |

## allin

入口：`allin_cli.py --help`；子命令 5 个

| 子命令 | 选项 | 子子命令 |
|---|---|---|
| `docs` | - | aliases audit-check backlinks index portfolio |
| `platform` | - | check-repos registry-count |
| `preset` | - | apply list show |
| `status` | --json --strict | - |
| `tools` | --name --quick | - |

## allin-governance

入口：`-m allin_governance --help`；子命令 15 个

| 子命令 | 选项 | 子子命令 |
|---|---|---|
| `deps` | --fix-hint --json --python --req --root | - |
| `facts` | --all --file --json --out --root --selftest | - |
| `gitee` | --desc --license-template --name --owner --repo --token --token-file | attach create public release remote selfcheck status upload whoami |
| `github` | --apply --json --owner --repos-root --token --token-file | create list public push remote sync verify whoami |
| `init` | --brownfield --diff --dry-run --force --license --no-git --reset-exemptions --with-exceptions | - |
| `ledger` | - | draft |
| `materials` | --check --out --root --status | - |
| `ml` | --version | check corpus eval route train |
| `pack` | --version | build build-all info selfcheck |
| `publish` | --repo --upload | build check release upload verify |
| `repocheck` | --collect-only --depth --dump-profile --exclude --fail-on --format --gates --json --min-severity --no-color --only-gates --output --profile --self --skip-rules --tests --version --workers | - |
| `scan` | --catalog --deep --dup-only --json --out --root --sim | - |
| `secrets-scan` | --exclude --format --only --rules | - |
| `venv` | --base --dry-run --json --root | - |
| `verify` | --quiet | - |

## allin-PKM

入口：`scripts/gen_index.py --help`；子命令 0 个

| 子命令 | 选项 | 子子命令 |
|---|---|---|

## peasy-ai

入口：`-m easy_ai --help`；子命令 26 个

| 子命令 | 选项 | 子子命令 |
|---|---|---|
| `agent` | - | list run show |
| `ai-knowledge` | - | - |
| `chat` | --ai-mode --session --ui | - |
| `config` | - | explain migrate show validate |
| `demo` | - | - |
| `doctor` | --config --json | - |
| `eval` | - | compare report run |
| `guard` | - | check |
| `index` | --yes | build context drop search stats |
| `init` | --force --path | - |
| `markov-demo` | - | - |
| `mcp` | - | connect list serve |
| `memory` | --yes | consolidate export forget import-legacy list search stats |
| `model` | - | chat list probe |
| `neural-train` | - | - |
| `paotuan` | - | - |
| `plugin` | - | list load show |
| `quality` | - | classify contract manifest review route select serve train |
| `run` | --agent --config --input --json --task --thread --workflow | - |
| `runs` | - | list replay resume show |
| `serve` | --config --host --port --token | - |
| `story` | --ai --data --ui | - |
| `tool` | --approval | approve call list schema |
| `trace` | - | doctor list show |
| `train` | - | - |
| `trpg` | - | dice enemy loot npc place quest |

## ai-dacao

入口：`main.py --help`；子命令 11 个

| 子命令 | 选项 | 子子命令 |
|---|---|---|
| `audit` | - | accept list negative |
| `bench` | --data --pretrain | - |
| `check` | --level | - |
| `eval` | - | - |
| `feedback` | --limit --role | - |
| `generate` | --seed | - |
| `ledger` | - | - |
| `pipeline` | --list-stages --resume --seed --stage | - |
| `route` | --text | - |
| `status` | - | - |
| `trace` | --detail --limit --path | - |
