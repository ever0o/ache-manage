# -*- coding: utf-8 -*-
"""Git 多端同步（方案 A）：数据导出为按表拆分的 JSON 快照，通过 git 提交/拉取，
导入时按 id 取并集、updated_at 新者胜进行合并。"""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
from datetime import datetime
from pathlib import Path

from . import database, repository

CONFIG_PATH = database.APP_DIR / "sync_config.json"
DATA_SUBDIR = "data"
# 导入顺序：先主表后从表，满足外键依赖
IMPORT_ORDER = ["users", "projects", "work_items", "activity_log",
                "attachments", "moods"]

DEFAULT_CONFIG = {
    "repo_dir": str(database.APP_DIR / "sync-repo"),
    "remote_url": "",
    "branch": "main",
    "user_name": "Ache Manager",
    "user_email": "ache-manager@local",
    "last_sync_at": "",
}


# ---------- 配置 ----------

def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- git 基础 ----------

def git_available() -> bool:
    return shutil.which("git") is not None


def _run_git(args: list[str], cwd: str | Path) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            ["git", *args], cwd=str(cwd), capture_output=True, text=True,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    output = (result.stdout + result.stderr).strip()
    return result.returncode == 0, output


def repo_initialized(cfg: dict) -> bool:
    return Path(cfg["repo_dir"]).expanduser().joinpath(".git").exists()


def init_repo(cfg: dict) -> str:
    """初始化本地同步仓库（幂等）：init + 提交身份 + 远程地址。返回错误信息，空串为成功。"""
    repo = Path(cfg["repo_dir"]).expanduser()
    repo.mkdir(parents=True, exist_ok=True)
    branch = cfg.get("branch") or "main"
    if not repo.joinpath(".git").exists():
        ok, out = _run_git(["init", "-b", branch], repo)
        if not ok:
            return f"git init 失败：{out}"
    _run_git(["config", "user.name", cfg.get("user_name") or "Ache Manager"], repo)
    _run_git(["config", "user.email",
              cfg.get("user_email") or "ache-manager@local"], repo)
    remote = (cfg.get("remote_url") or "").strip()
    if remote:
        ok, out = _run_git(["remote", "get-url", "origin"], repo)
        if ok and out.strip() != remote:
            _run_git(["remote", "set-url", "origin", remote], repo)
        elif not ok:
            _run_git(["remote", "add", "origin", remote], repo)
    return ""


# ---------- JSON 快照 ----------

def export_snapshot(cfg: dict) -> str:
    """导出数据库为 JSON 快照并提交。返回提示信息，空串表示已提交。"""
    repo = Path(cfg["repo_dir"]).expanduser()
    data_dir = repo / DATA_SUBDIR
    data_dir.mkdir(parents=True, exist_ok=True)
    for table in repository.SYNC_TABLES:
        rows = repository.export_table(table)
        (data_dir / f"{table}.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    meta = {
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "host": socket.gethostname(),
    }
    (data_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    ok, out = _run_git(["add", "-A"], repo)
    if not ok:
        return f"git add 失败：{out}"
    ok, out = _run_git(["status", "--porcelain"], repo)
    if ok and not out.strip():
        return "数据无变化，未产生提交"
    ok, out = _run_git(
        ["commit", "-m", f"sync: snapshot {meta['exported_at']}"], repo)
    if not ok:
        return f"git commit 失败：{out}"
    return ""


def import_snapshot(cfg: dict) -> tuple[str, dict]:
    """从快照合并导入数据库。返回 (错误信息, {表: 结果描述})。"""
    data_dir = Path(cfg["repo_dir"]).expanduser() / DATA_SUBDIR
    if not data_dir.exists():
        return "同步目录下还没有 data/ 快照，请先导出或拉取", {}
    stats: dict[str, str] = {}
    for table in IMPORT_ORDER:
        path = data_dir / f"{table}.json"
        if not path.exists():
            continue
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            stats[table] = "已跳过（存在合并冲突标记或文件损坏）"
            continue
        inserted, updated = repository.import_table_merged(table, rows)
        stats[table] = f"新增 {inserted}，更新 {updated}"
    return "", stats


# ---------- 拉取 / 推送 ----------

def pull(cfg: dict) -> str:
    if not (cfg.get("remote_url") or "").strip():
        return "未配置远程仓库，跳过拉取"
    repo = Path(cfg["repo_dir"]).expanduser()
    branch = cfg.get("branch") or "main"
    ok, out = _run_git(["pull", "--no-rebase", "origin", branch], repo)
    return "" if ok else f"git pull 失败：{out}"


def push(cfg: dict) -> str:
    if not (cfg.get("remote_url") or "").strip():
        return "未配置远程仓库，跳过推送"
    repo = Path(cfg["repo_dir"]).expanduser()
    branch = cfg.get("branch") or "main"
    ok, out = _run_git(["push", "-u", "origin", branch], repo)
    return "" if ok else f"git push 失败：{out}"


# ---------- 组合流程 ----------

def sync_down(cfg: dict) -> tuple[list[str], bool]:
    """拉取并合并：git pull → 快照导入。返回 (日志行, 数据是否变化)。"""
    logs = [f"[拉取] {pull(cfg) or '完成'}"]
    changed = False
    err, stats = import_snapshot(cfg)
    if err:
        logs.append(f"[导入] {err}")
    else:
        for table, desc in stats.items():
            logs.append(f"[导入] {table}: {desc}")
            if "跳过" not in desc and not desc.startswith("新增 0，更新 0"):
                changed = True
    if changed:
        cfg["last_sync_at"] = datetime.now().isoformat(timespec="seconds")
    return logs, changed


def sync_up(cfg: dict) -> list[str]:
    """提交并推送：快照导出 → git push。返回日志行。"""
    err = export_snapshot(cfg)
    logs = [f"[快照] {err or '已提交'}"]
    logs.append(f"[推送] {push(cfg) or '完成'}")
    cfg["last_sync_at"] = datetime.now().isoformat(timespec="seconds")
    return logs
