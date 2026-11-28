# 信任根登记表（验证者侧）

这里放**公钥**（一个指纹一个文件），供任何验证方核对签名：

```bash
govrule identity verify --record <run|receipt>.json --trust <本目录>
govrule receipt verify --receipt <receipt>.json --trust <本目录>
```

## 为什么在 agent 仓

调研（REC-060）：TUF / Sigstore / Debian / SSH **没有一家让被验证方自带信任根**。
签名者的 `evidence/identity/public.json` 只能自证；验证者应持有独立的登记表。

`agent` 是契约与装配层，把「谁被信任」放在这里，符合「入口持有契约、不持有数据」的分工。
长期方案是独立 `trust` 仓（待放行），当前先落在 agent/trust/keys。

## 纪律

- **只放公钥**，私钥永不入任何仓；
- 新增/轮换：复制 public.json 为 `<fingerprint>.json`，并更新使用方契约里的 `trust.fingerprint`；
- 吊销：把文件改名为 `<fingerprint>.retired.json`（保留历史，不删除）；
- 旧记录仍用其 `signature.key_fingerprint` + 本目录对应文件验证；轮换不使旧签名失效。
