"""Every name the demo seed hands to a create schema must pass that schema's pattern.

The seed runs against a full stack and takes minutes to reach, so a bad name found
there is expensive. This test reads the seed source and checks the names in
milliseconds, without touching any service.
"""

import ast
import re
from pathlib import Path

import backupvault.demo.seed as seed_module
from backupvault.resources.schemas import NAME

HELPERS = {"conn", "job"}


def _literal(node: ast.expr) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _seed_names() -> list[str]:
    tree = ast.parse(Path(seed_module.__file__).read_text())
    names: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if called.endswith("Create") or called in HELPERS:
            for kw in node.keywords:
                if kw.arg == "name" and (value := _literal(kw.value)) is not None:
                    names.append(value)
            if called in HELPERS and node.args and (value := _literal(node.args[0])) is not None:
                names.append(value)
    return names


def test_seed_names_are_found() -> None:
    assert len(_seed_names()) >= 15


def test_seed_names_match_the_name_pattern() -> None:
    bad = [n for n in _seed_names() if not re.fullmatch(NAME, n) or len(n) > 64]
    assert bad == []
