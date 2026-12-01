"""根定位单一事实来源——全仓禁止再写 Path(__file__) 推导（2026-12-01 前置工作）。

为什么：wheel 安装态下 ``__file__`` 落在 site-packages，而数据面（capabilities.yml、
facts/、trust/、docs/guide、config/）按既有纪律**不随包**、只存在于源码锚点。
散落的推导会让每个命令各错各的——wiring 11 边全 fail、capabilities「目录不可读」
即安装态实证。

三个根，语义分明：

- **REPOS**　发布区根（各仓并排位置）。安装态用 ``AGENT_REPOS_ROOT`` 显式指路
  （对照 Ansible 的 ANSIBLE_COLLECTIONS_PATH：数据面永远在源码，路径用环境变量指）；
  源码形态未设环境变量时回退到代码根的父目录——此时恰是发布区根，行为不变。
- **DATA_ROOT**　agent 仓**源码锚点**（REPOS/agent）。源码形态下与代码根重合；
  安装形态下指向源码检出的 agent 仓。所有数据读取（capabilities.yml / facts /
  trust / docs/guide / config）一律锚这里。
- **CODE_ROOT**　包目录自身（import 用）。源码形态 = 仓根/agent；安装形态 =
  site-packages/agent——**禁止**用它定位任何数据。
"""

from __future__ import annotations

import os
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parent.parent

REPOS = (
    Path(os.environ["AGENT_REPOS_ROOT"])
    if "AGENT_REPOS_ROOT" in os.environ
    else CODE_ROOT.parent
)

DATA_ROOT = REPOS / "agent"
