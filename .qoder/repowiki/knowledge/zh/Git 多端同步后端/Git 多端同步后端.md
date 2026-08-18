---
kind: external_dependency
name: Git 多端同步后端
slug: git
category: external_dependency
category_hints:
    - vendor_identity
    - client_constraint
scope:
    - '**'
---

通过调用 git CLI 实现 JSON 快照（按表拆分）的多设备同步：本地仓库默认 `~/.ache-manager/sync-repo`，远程仓库为任意私有 Git 服务（GitHub / Gitee 等），认证方式为用户本机已配置的 SSH key 或 token。合并策略为按 id 取并集，项目/工作项冲突时以 `updated_at` 新者胜出；损坏的快照文件自动跳过并告警。附件元数据进入 Git，附件本体不纳入版本控制。