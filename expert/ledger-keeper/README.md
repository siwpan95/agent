# 月账执事（ledger-keeper）

> 月账差额 / 入账天数 / 任务账本；不做发布、结构变更、外发

## 这个包是什么

同一 `agent` 内核派生的**专家门面**：决策语义（路由/授权/判读/拦截）全部来自
`<REPOS_ROOT>/agent/expertise.yml`，本包只有人设、触发面与可见命令子集（6 条）。

## 安装

```bash
python expert/install.py --package expert/ledger-keeper
```

## 无平台也能用

```bash
python -m agent expertise check          # 真身与投影一致
python -m agent expertise route "<原话>" --json
python -m agent entry --matrix            # 五仓统一入口
```

## 边界

- 本卡的决策段是**渲染产物**，手改会被 `agent expertise check` 判红。
- 改判据只改 `expertise.yml`，再 `--write`，本包随之更新。
- 门面共享同一内核，不复制任何判据；门面之间授权级一致。

## 机器绑定（月账/凭据）

月账入库前必须封存：见 [`MACHINE-BINDING.md`](MACHINE-BINDING.md)。
要给别人解 → 口令（sop_crypto）；只在本机看 → 机器绑定（tntlang machine）。
