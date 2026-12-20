from __future__ import annotations

import ast
from pathlib import Path

AADESH_DIR = Path(__file__).resolve().parent.parent / "aadesh"

PURE_MODULES = (
    "resolver.py",
    "models.py",
    "issuers.py",
    "households.py",
    "cedar_adapter.py",
)

FORBIDDEN_IMPORTS = {"boto3", "botocore", "os", "requests", "random", "uuid"}
FORBIDDEN_ATTR_CALLS = {
    ("datetime", "now"),
    ("datetime", "utcnow"),
    ("datetime", "today"),
    ("date", "today"),
    ("time", "time"),
}


def test_pure_modules_have_no_forbidden_imports_or_calls():
    violations: list[str] = []
    for filename in PURE_MODULES:
        path = AADESH_DIR / filename
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in FORBIDDEN_IMPORTS:
                        violations.append(f"{filename}:{node.lineno} forbidden import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").split(".")[0]
                if mod in FORBIDDEN_IMPORTS:
                    violations.append(f"{filename}:{node.lineno} forbidden from-import {node.module}")
            elif isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                    pair = (func.value.id, func.attr)
                    if pair in FORBIDDEN_ATTR_CALLS:
                        violations.append(f"{filename}:{node.lineno} forbidden call {pair[0]}.{pair[1]}()")
                    if func.value.id == "uuid":
                        violations.append(f"{filename}:{node.lineno} forbidden call uuid.{func.attr}()")

    assert violations == [], "Purity violations:\n" + "\n".join(violations)


def test_api_never_imports_strands():
    path = AADESH_DIR / "api.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "strands":
                    offenders.append(f"api.py:{node.lineno}")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] == "strands":
                offenders.append(f"api.py:{node.lineno}")
    assert offenders == [], f"api.py must not import strands: {offenders}"


def test_only_cedar_adapter_imports_cedarpy():
    offenders: list[str] = []
    for path in AADESH_DIR.rglob("*.py"):
        if path.name == "cedar_adapter.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] == "cedarpy":
                        offenders.append(f"{path}:{node.lineno}")
            elif isinstance(node, ast.ImportFrom):
                if (node.module or "").split(".")[0] == "cedarpy":
                    offenders.append(f"{path}:{node.lineno}")
    assert offenders == [], f"cedarpy imported outside cedar_adapter.py: {offenders}"
