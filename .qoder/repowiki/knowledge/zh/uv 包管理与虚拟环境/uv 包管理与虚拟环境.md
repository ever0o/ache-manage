---
kind: external_dependency
name: uv 包管理与虚拟环境
slug: uv
category: external_dependency
category_hints:
    - vendor_identity
    - client_constraint
scope:
    - '**'
---

项目通过 `uv` 管理依赖与虚拟环境，`pyproject.toml` 中配置清华源 `https://pypi.tuna.tsinghua.edu.cn/simple/` 作为默认索引。`.python-version` 锁定 Python 3.13，避免 uv 选择 Anaconda 解释器导致 PySide6 运行时 DLL 冲突。