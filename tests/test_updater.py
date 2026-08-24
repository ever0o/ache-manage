# -*- coding: utf-8 -*-
"""updater 单元测试：版本解析/比较、资产选择、Releases 响应解析（不联网）。"""
from __future__ import annotations

import pytest

from app import updater
from app.updater import UpdateError


# ---------- 版本解析与比较 ----------

def test_parse_version_basic():
    assert updater.parse_version("1.2.3") == (1, 2, 3)
    assert updater.parse_version("v1.2.3") == (1, 2, 3)
    assert updater.parse_version("V2.0") == (2, 0)
    assert updater.parse_version("1.2.3-beta1") == (1, 2, 3)
    assert updater.parse_version("1.2.3+build5") == (1, 2, 3)


def test_parse_version_invalid():
    assert updater.parse_version("") == (0,)
    assert updater.parse_version("abc") == (0,)
    assert updater.parse_version(None) == (0,)


def test_version_compare():
    assert updater.parse_version("1.10.0") > updater.parse_version("1.9.9")
    assert updater.parse_version("1.3.0") == updater.parse_version("v1.3.0")
    assert updater.parse_version("0.9") < updater.parse_version("1.0.0")


# ---------- Releases 响应解析 ----------

SAMPLE_RELEASE = {
    "tag_name": "v9.9.9",
    "body": "- 新功能 A\n- 修复 B",
    "assets": [
        {"name": "AcheManager-Setup-9.9.9.exe",
         "browser_download_url": "https://example.com/setup.exe"},
        {"name": "AcheManager-9.9.9-macos.dmg",
         "browser_download_url": "https://example.com/app.dmg"},
        {"name": "source.zip", "browser_download_url": ""},
    ],
}


def test_parse_release():
    r = updater.parse_release(SAMPLE_RELEASE)
    assert r["version"] == "9.9.9"
    assert "新功能 A" in r["changelog"]
    # 无下载地址的资产被过滤
    assert "source.zip" not in r["assets"]
    assert r["assets"]["AcheManager-Setup-9.9.9.exe"].endswith("setup.exe")


def test_parse_release_requires_tag():
    with pytest.raises(UpdateError):
        updater.parse_release({"assets": []})


# ---------- 平台资产选择 ----------

def test_pick_asset_by_platform():
    assets = updater.parse_release(SAMPLE_RELEASE)["assets"]
    assert updater.pick_asset(assets, platform="win32").endswith("setup.exe")
    assert updater.pick_asset(assets, platform="darwin").endswith("app.dmg")
    assert updater.pick_asset(assets, platform="linux") is None
    assert updater.pick_asset({}, platform="win32") is None


# ---------- 检查结果 ----------

def test_build_check_result_flags_update(monkeypatch):
    monkeypatch.setattr(updater.sys, "platform", "win32")
    result = updater.build_check_result(updater.parse_release(SAMPLE_RELEASE))
    assert result["has_update"] is True
    assert result["version"] == "9.9.9"
    assert result["download_url"].endswith("setup.exe")


def test_build_check_result_no_update(monkeypatch):
    monkeypatch.setattr(updater, "APP_VERSION", "99.0.0")
    result = updater.build_check_result(updater.parse_release(SAMPLE_RELEASE))
    assert result["has_update"] is False
