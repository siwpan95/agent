# 例行治理复验（agent audit）执行记录

## 2026-11-29 09:17 (+08)
- 命令：`python -m agent audit --record --freshness-days 7 --ca-review-days 30 --legacy` → exit 1
- 结果：checked 8 / failed 4 / unsigned 2
- 失败性质：4 份 receipt 的 `artifacts: FAIL`，原因均为「本地找不到制品，无法复算」（dist/ 只剩 1.31.3，历史版本 1.1.0/1.2.0/1.4.0/1.14.0 制品已不在），**签名全部 ok**；不属于「签名不符 / 停摆 / CA 过期 / legacy 到期仍在用」四类。
- 停摆：最近成功 0.4 天前，OK。
- CA：2 份锚未临期（review_due 均 2027-05-27，约 179 天）。
- LEGACY：1 把 `847a57879b89df74`，用 5/8 条，剩 122 天，到期后 0。
- 未签名：2 份 run（20261128T112533Z、20261128T120900Z），历史遗留，非篡改。
- 写入：仅 `trust/audit-log.jsonl` 追加 1 行（--record 授权）。仓内既有未提交改动 `agent/__main__.py`、`agent/check.py`、`agent/home.py` 非本次产生。
- 遗留待办（未执行，需放行）：制品可复算缺口——要么在 dist/ 保留历史制品，要么在收据里接受「制品缺失=不可验证」并显式降级。
