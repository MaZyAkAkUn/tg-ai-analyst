"""Validate UTF-8 Markdown files and repository-local links."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
LINK_PATTERN = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
IGNORED_PARTS = {".git", ".venv", "node_modules", "data"}


def markdown_files() -> list[Path]:
    return sorted(
        path
        for path in ROOT.rglob("*.md")
        if not any(part in IGNORED_PARTS for part in path.parts)
    )


def local_target(document: Path, raw_target: str) -> Path | None:
    target = raw_target.strip().strip("<>")
    if not target or target.startswith(("#", "http://", "https://", "mailto:")):
        return None
    target = unquote(target.split("#", 1)[0])
    if not target:
        return None
    return (document.parent / target).resolve()


def api_routes() -> set[str]:
    tree = ast.parse((ROOT / "app" / "main.py").read_text(encoding="utf-8"))
    routes: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not decorator.args:
                continue
            function = decorator.func
            if not isinstance(function, ast.Attribute):
                continue
            if function.attr not in {"get", "post", "put", "patch", "delete"}:
                continue
            route = decorator.args[0]
            if isinstance(route, ast.Constant) and isinstance(route.value, str):
                if route.value.startswith("/api/"):
                    routes.add(route.value)
    return routes


def main() -> int:
    errors: list[str] = []
    files = markdown_files()
    for path in files:
        relative = path.relative_to(ROOT)
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"invalid UTF-8: {relative}")
            continue

        for line_number, line in enumerate(text.splitlines(), start=1):
            for match in LINK_PATTERN.finditer(line):
                target = local_target(path, match.group(1))
                if target is not None and not target.exists():
                    errors.append(
                        f"missing local link: {relative}:{line_number} -> "
                        f"{match.group(1)}"
                    )

    api_document = (ROOT / "docs" / "API.md").read_text(encoding="utf-8")
    for route in sorted(api_routes()):
        if route not in api_document:
            errors.append(f"undocumented API route: {route}")

    if errors:
        print("Documentation check failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(f"Documentation check passed ({len(files)} Markdown files checked).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
