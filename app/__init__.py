# ache-manager 应用包
import sys
from pathlib import Path


def resource_path(rel: str) -> Path:
    """解析资源文件路径：开发环境用源码目录，打包后用 _MEIPASS 解压目录。

    PyInstaller --add-data 将资源放在 _MEIPASS/app/<rel>，依次探测两个候选位置。
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidates = (Path(base) / "app" / rel, Path(base) / rel)
        for path in candidates:
            if path.exists():
                return path
        return candidates[0]
    return Path(__file__).parent / rel
