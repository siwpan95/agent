"""契约版本的单一事实源。

借鉴 superengine 的纪律：**契约版本不跟随任何一仓发版**。
各被治理仓用 agent.contract.yml 声明自己遵守的契约，本模块只定义版本与兼容区间。
"""

CONTRACT_VERSIONS = {
    "entry": 1,      # agent.contract.yml 的形状
    "catalog": 1,    # allin-governance scan --catalog 的形状（消费方契约的版本）
}

#: 各仓可声明支持的入口契约区间；超出即装配失败（fail-loud）
SUPPORTED_ENTRY = (1, 1)
