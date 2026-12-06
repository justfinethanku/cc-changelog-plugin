"""Enforce the per-file Python comment ratchet in .comment-ratchet.json."""

import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tokenize
import unittest


ROOT = Path(__file__).resolve().parents[1]
RATCHET_PATH = ROOT / ".comment-ratchet.json"

DIRECTIVE_PATTERNS = (
    re.compile(r"^#\s*-\*-\s*coding[:=]\s*[-\w.]+\s*-\*-\s*$"),
    re.compile(r"^#\s*coding[:=]\s*[-\w.]+"),
    re.compile(r"^#\s*noqa(?:\b|:)", re.IGNORECASE),
    re.compile(r"^#\s*type:\s*ignore\b", re.IGNORECASE),
    re.compile(r"^#\s*pyright:\s*", re.IGNORECASE),
    re.compile(r"^#\s*pragma:\s*no\s+cover\b", re.IGNORECASE),
    re.compile(r"^#\s*pylint:\s*(?:disable|enable)=", re.IGNORECASE),
    re.compile(r"^#\s*ruff:\s*noqa\b", re.IGNORECASE),
    re.compile(r"^#\s*fmt:\s*(?:off|on|skip)\b", re.IGNORECASE),
    re.compile(r"^#\s*isort:\s*(?:skip|off|on)\b", re.IGNORECASE),
    re.compile(r"^#\s*mypy:\s*", re.IGNORECASE),
    re.compile(r"^#\s*nosec\b", re.IGNORECASE),
    re.compile(r"(?:^|\W)(?:SPDX-License-Identifier|Copyright\s+\(c\)|MIT License|Apache License)", re.IGNORECASE),
)


def is_tool_directive(line_no, text):
    if line_no == 1 and text.startswith("#!"):
        return True
    return any(pattern.search(text) for pattern in DIRECTIVE_PATTERNS)


def parse_ratchet_limit(entry):
    if isinstance(entry, int) and not isinstance(entry, bool) and entry >= 0:
        return entry, entry
    if isinstance(entry, list) and len(entry) == 2 and all(
        isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in entry
    ):
        return entry[0], entry[1]
    if isinstance(entry, dict):
        comments = int(entry.get("comments", 0))
        lines = int(entry.get("lines", comments))
        return comments, lines
    return 0, 0


def count_non_directive_comments(source):
    comment_lines = []
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    for tok in tokens:
        if tok.type == tokenize.COMMENT and not is_tool_directive(tok.start[0], tok.string):
            comment_lines.append((tok.start[0], tok.start[1], tok.string))

    if not comment_lines:
        return 0, 0

    groups = 0
    prev_line = None
    prev_col = None
    for line_no, col, _ in comment_lines:
        if prev_line is None or line_no != prev_line + 1 or col != prev_col:
            groups += 1
        prev_line = line_no
        prev_col = col
    return groups, len(comment_lines)


def check_source_against_ratchet(rel_path, source, ratchet_files):
    comments, lines = count_non_directive_comments(source)
    if comments == 0 and lines == 0:
        return []
    max_comments, max_lines = parse_ratchet_limit(ratchet_files.get(rel_path, 0))
    errors = []
    if comments > max_comments:
        errors.append(
            f"{rel_path}: {comments} non-directive comments exceed ratchet limit {max_comments}"
        )
    if lines > max_lines:
        errors.append(
            f"{rel_path}: {lines} non-directive comment lines exceed ratchet limit {max_lines}"
        )
    return errors


def tracked_python_files(repo_root=ROOT):
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo_root), "ls-files", "--cached", "--others", "--exclude-standard", "*.py"],
            text=True,
        )
        return sorted(line for line in out.splitlines() if line and (repo_root / line).is_file())
    except (OSError, subprocess.SubprocessError):
        return sorted(
            p.relative_to(repo_root).as_posix()
            for p in repo_root.rglob("*.py")
            if ".git" not in p.parts
        )


def load_ratchet(path=RATCHET_PATH):
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("files", {})


def tighten_ratchet(repo_root=ROOT, ratchet_path=RATCHET_PATH):
    files = {}
    for rel in tracked_python_files(repo_root):
        source = (repo_root / rel).read_text(encoding="utf-8")
        comments, lines = count_non_directive_comments(source)
        if comments == 0 and lines == 0:
            continue
        files[rel] = comments if comments == lines else [comments, lines]
    ratchet_path.write_text(json.dumps({"files": files}, indent=2) + "\n", encoding="utf-8")


class CommentRatchetTests(unittest.TestCase):
    def test_repository_files_respect_ratchet(self):
        ratchet_files = load_ratchet()
        violations = []
        for rel in tracked_python_files():
            source = (ROOT / rel).read_text(encoding="utf-8")
            violations.extend(check_source_against_ratchet(rel, source, ratchet_files))
        self.assertEqual(violations, [], "\n".join(violations))

    def test_rejects_new_comments_in_unlisted_file(self):
        errors = check_source_against_ratchet("new_file.py", "x = 1  # tautology\n", {})
        self.assertTrue(errors)

    def test_rejects_exceeding_comment_count(self):
        source = "# record one\nx = 1\n# record two\ny = 2\n"
        errors = check_source_against_ratchet("mod.py", source, {"mod.py": 1})
        self.assertTrue(any("comments exceed" in e for e in errors))

    def test_rejects_growing_one_line_record_into_multiline(self):
        source = "# line one\n# line two\nx = 1\n"
        errors = check_source_against_ratchet("mod.py", source, {"mod.py": 1})
        self.assertTrue(any("comment lines exceed" in e for e in errors))

    def test_accepts_tool_directives_and_strings(self):
        source = (
            "#!/usr/bin/env python3\n"
            "# SPDX-License-Identifier: MIT\n"
            "import os  # noqa: F401\n"
            "x: int = 'bad'  # type: ignore[assignment]\n"
            "url = 'https://example.com/#not-a-comment'\n"
            "if False:  # pragma: no cover\n"
            "    pass\n"
        )
        errors = check_source_against_ratchet("mod.py", source, {})
        self.assertEqual(errors, [])

    def test_accepts_files_within_or_below_ratchet(self):
        self.assertEqual(
            check_source_against_ratchet("mod.py", "# kept record\nx = 1\n", {"mod.py": 1}),
            [],
        )
        self.assertEqual(
            check_source_against_ratchet("mod.py", "x = 1\n", {"mod.py": 1}),
            [],
        )


if __name__ == "__main__":
    if "--tighten" in sys.argv:
        tighten_ratchet()
    else:
        unittest.main()
