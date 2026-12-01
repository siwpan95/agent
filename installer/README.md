# installer · 路线 A 引导式安装包

> 四仓整体打包项目书（allin `docs/记录/专题/四仓整体打包_项目书_2026-12-01.md`）§7.3 路线 A 本体。
> 形态：**附件 zip = install 脚本 + 三 wheel + 全量依赖闭包 + 哈希锁**；安装自检 = `agent check`（不绿即安装失败）。

## 一句话用法

```powershell
# 构建（联网期，依赖解析在准备机完成）
python installer/build_bundle.py --repos E:\projects\repos

# 安装（目标机，零索引零下载）
powershell -ExecutionPolicy Bypass -File installer\bundle\install.ps1 -ReposRoot E:\projects\repos
```

## bundle 布局

| 文件 | 作用 |
|---|---|
| `wheels/*.whl` | 全量闭包：agent-control + govrule + allin-governance 三本地包 + 全部传递依赖（目标平台标签） |
| `requirements-lock.txt` | **hash-checking mode** 锁文件，每行 `name==ver --hash=sha256:...` |
| `SHA256SUMS` | 同哈希的 sha256sum 兼容清单（安装前逐个复核） |
| `install.ps1` | 安装脚本（纯 ASCII——PS 5.1 对无 BOM UTF-8 会乱码，勿加中文） |
| `installer-manifest.yml` | 构建溯源：时间 / 三仓 commit / python·pip 版本 / 索引 |

## 安装脚本四步（fail-loud）

1. **源码锚点核对**：`-ReposRoot` 下四仓（agent/allin/allin-governance/govrule）各仓根须有 `agent.contract.yml`——数据面（capabilities.yml / facts / trust / rules / docs）**永远在源码，不随 wheel**；
2. **哈希复核**：逐 wheel 对 SHA256SUMS；
3. **净室 venv + 离线安装**：`--no-index --find-links --require-hashes`，装后 `pip check`；venv 已存在则拒绝（`-Force` 重建，旧环境留作回滚）；
4. **安装自检**：`AGENT_REPOS_ROOT` 注入后跑 `agent check`——四仓判据 + agent-contract 任一不绿即安装失败。

`-SetUserEnv` 把 `AGENT_REPOS_ROOT` 写进用户环境（新 shell 生效）；不加则仅自检进程内生效，日常用 `$env:AGENT_REPOS_ROOT = ...` 指路。

## 边界与已知项

- 闭包按**构建机平台标签**解析（cryptography 等带 cp/abi/win_amd64 tag），跨平台安装需在对应平台重建 bundle；
- 构建期需要索引（默认腾讯云镜像，`--index` 可覆盖）；安装期**零网络**；
- agent 仓自身也是数据锚：数据面在源码检出，`roots.py` 的 `DATA_ROOT = REPOS/agent` 负责定位（见 `agent/roots.py` docstring）。
