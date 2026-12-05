"""接口目录与兼容检测的测试（统一接口标准 v0 现状版）。

核心断言：**删除/重命名子命令或选项必须判破坏**（对应「删改名升主版本」规则），
新增只是兼容。没有这条，--check 就只是"两次输出相等"的空壳。
"""

from __future__ import annotations

import copy
import unittest

from tools.export_interfaces import diff


def _cat(subs: dict, options: list[str] | None = None) -> dict:
    return {"schema": "allin.interfaces/v0",
            "entries": {"r": {"entry": "x", "options": options or [], "subs": subs}}}


class TestDiff(unittest.TestCase):
    def test_add_subcommand_is_compatible(self):
        old = _cat({"a": {"options": []}})
        new = copy.deepcopy(old)
        new["entries"]["r"]["subs"]["b"] = {"options": []}
        compat, breaking = diff(old, new)
        self.assertEqual(breaking, [])
        self.assertTrue(any("新增子命令" in c for c in compat))

    def test_remove_subcommand_is_breaking(self):
        old = _cat({"a": {"options": []}, "b": {"options": []}})
        new = copy.deepcopy(old)
        del new["entries"]["r"]["subs"]["b"]
        compat, breaking = diff(old, new)
        self.assertTrue(any("删除" in b for b in breaking), breaking)

    def test_rename_subcommand_is_breaking(self):
        old = _cat({"a": {"options": []}})
        new = _cat({"a2": {"options": []}})
        compat, breaking = diff(old, new)
        self.assertTrue(any("删除/重命名" in b for b in breaking))

    def test_add_option_is_compatible(self):
        old = _cat({"a": {"options": ["--x"]}})
        new = copy.deepcopy(old)
        new["entries"]["r"]["subs"]["a"]["options"].append("--y")
        compat, breaking = diff(old, new)
        self.assertEqual(breaking, [])
        self.assertTrue(any("新增选项" in c for c in compat))

    def test_remove_option_is_breaking(self):
        old = _cat({"a": {"options": ["--x", "--y"]}})
        new = copy.deepcopy(old)
        new["entries"]["r"]["subs"]["a"]["options"] = ["--x"]
        compat, breaking = diff(old, new)
        self.assertTrue(any("--y" in b for b in breaking), breaking)

    def test_repo_vanished_is_breaking(self):
        old = _cat({"a": {"options": []}})
        new = {"schema": "allin.interfaces/v0", "entries": {}}
        compat, breaking = diff(old, new)
        self.assertTrue(any("消失" in b for b in breaking))


if __name__ == "__main__":
    unittest.main()
