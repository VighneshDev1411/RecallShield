import importlib.util
import json
from pathlib import Path

SCANNER_PATH = next(
    parent / "scripts" / "check_no_comments.py"
    for parent in Path(__file__).resolve().parents
    if (parent / "scripts" / "check_no_comments.py").exists()
)
spec = importlib.util.spec_from_file_location("check_no_comments", SCANNER_PATH)
assert spec is not None and spec.loader is not None
scanner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scanner)


def kinds(findings):
    return [finding.kind for finding in findings]


def test_python_comment_is_reported():
    assert kinds(scanner.python_findings("x = 1  # note\n", "f.py")) == ["python-comment"]


def test_python_hash_inside_string_is_not_a_comment():
    assert scanner.python_findings("url = 'https://example.com/#anchor'\n", "f.py") == []


def test_python_docstrings_are_reported():
    source = 'def f():\n    """Explain."""\n    return 1\n'
    assert kinds(scanner.python_findings(source, "f.py")) == ["python-docstring"]


def test_module_docstring_is_reported():
    assert kinds(scanner.python_findings('"""Module."""\nx = 1\n', "f.py")) == ["python-docstring"]


def test_notebook_code_cells_are_scanned_and_markdown_ignored(tmp_path):
    notebook = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Heading with hash\n"]},
            {"cell_type": "code", "source": ["%matplotlib inline\n", "value = 1\n"]},
            {"cell_type": "code", "source": ["value = 2  # TODO\n"]},
        ]
    }
    path = tmp_path / "n.ipynb"
    path.write_text(json.dumps(notebook))
    findings = scanner.notebook_findings(path, "n.ipynb")
    assert [(f.path, f.kind) for f in findings] == [("n.ipynb#cell2", "python-comment")]


def test_yaml_comment_reported_but_url_fragment_and_block_scalar_are_not():
    source = "a: https://x.example/#frag\nb: '#quoted'\nc: |\n  # literal text\n  more\n# real comment\n"
    findings = scanner.yaml_findings(source, "f.yaml")
    assert [(f.line, f.kind) for f in findings] == [(6, "yaml-comment")]


def test_shell_comment_reported_but_shebang_allowed():
    findings = scanner.hash_comment_findings("#!/bin/sh\necho '#not'\n# comment\n", "s.sh", allow_shebang=True)
    assert [f.line for f in findings] == [3]


def test_makefile_inline_comment_reported():
    findings = scanner.hash_comment_findings("up:\n\tdocker compose up  # start\n", "Makefile", allow_shebang=False)
    assert [f.line for f in findings] == [2]


def test_sql_line_and_block_comments_reported_outside_strings():
    source = "SELECT '--not' AS a; -- yes\n/* block */ SELECT 1;\n"
    assert kinds(scanner.c_style_findings(source, "q.sql", "--")) == ["line-comment", "block-comment"]


def test_css_block_comment_reported_but_url_slashes_ignored():
    source = "a { background: url('https://x/y.png'); }\n/* note */\n"
    assert kinds(scanner.c_style_findings(source, "s.css", None)) == ["block-comment"]


def test_clean_files_pass(tmp_path):
    path = tmp_path / "clean.py"
    path.write_text("def add(a: int, b: int) -> int:\n    return a + b\n")
    findings, _excluded, scanned = scanner.scan([path])
    assert findings == []
    assert scanned == 1


def test_lockfiles_are_excluded_and_recorded(tmp_path):
    path = tmp_path / "uv.lock"
    path.write_text("# generated\n")
    findings, excluded, _ = scanner.scan([path])
    assert findings == []
    assert list(excluded.values()) == ["lockfile"]
