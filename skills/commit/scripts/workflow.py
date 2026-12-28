#!/usr/bin/env python3
"""Allocate changelog entries and publish model-written indexes. No Git writes."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata
from urllib.parse import unquote_to_bytes


def git_path(option):
    return Path(subprocess.check_output(
        ["git", "rev-parse", option], text=True).strip()).resolve()


def atomic_write(path, content):
    if path.is_symlink():
        raise ValueError(f"refusing symlink: {path}")
    fd, tmp = tempfile.mkstemp(prefix=".changelog-write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def changelog_lock():
    directory = git_path("--show-toplevel") / "changelog"
    if directory.is_symlink():
        raise ValueError("refusing symlink changelog directory")
    directory.mkdir(exist_ok=True)
    # Persistent advisory lock: never unlink it (waiters may hold its inode).
    lock = git_path("--git-common-dir") / "changelog.lock"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        yield directory


def read_draft(draft):
    content = Path(draft).read_bytes()
    if not content.decode("utf-8-sig", errors="replace").strip():
        raise ValueError("blank changelog draft; finish writing the Markdown and retry")
    return content


def generate(name, draft):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{4}-[A-Za-z0-9-]+\.md", name):
        raise ValueError("expected minute timestamp and alphanumeric/hyphen slug")
    with changelog_lock() as directory, tempfile.TemporaryDirectory(
            dir=directory, prefix=".changelog-write-") as temp:
        content = read_draft(draft)
        pending = Path(temp) / name
        fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "wb") as entry:
            entry.write(content)
            entry.flush()
            os.fsync(entry.fileno())
        # Publish the complete file without replacing any existing name.
        suffix = 0
        while True:
            path = directory / (name if not suffix else f"{Path(name).stem}-{suffix}.md")
            try:
                os.link(pending, path)
                break
            except FileExistsError:
                suffix += 1
        print(f"changelog/{path.name}", flush=True)


def mentioned_entries(content, names):
    """Prefer a complete basename to shorter entries inside it.

    Escaped punctuation and percent-encoded bytes can extend a basename.
    Compare names literally. An encoded link to one entry cannot also
    mention a different entry named after the encoded destination, even
    if the link was copied from a different directory or repository.
    """
    if not names:
        return set()
    text = os.fsdecode(content)
    alternatives = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))

    def continues_slug(char):
        """Include non-word continuations in the match so a rejected span consumes no text."""
        category = unicodedata.category(char)
        return (category.startswith("M") or category == "Pc"
                or char in "\u00ad\u200c\u200d\u2060"
                or (category == "Pd" and "HYPHEN" in unicodedata.name(char, "")))

    extra = "".join(sorted(char for char in set(text) if not char.isascii() and continues_slug(char)))
    word = r"\w" + re.escape(extra)
    encoded_byte = r"%[0-9a-fA-F]{2}"
    continuation = rf"[{word}-]|\\[_-]|{encoded_byte}|\\?\.(?:[{word}]|\\_|{encoded_byte})"

    escapable = r"[\\_.-]"
    initial_escape = rf"(?:\\(?={escapable}))??"
    pattern = re.compile(
        rf"(?<![{word}.-])(_*?){initial_escape}({alternatives})\1(?!{continuation})"
        rf"|\\{escapable}")
    aliases = {name for name in names if re.search(encoded_byte, name)
               and os.fsdecode(unquote_to_bytes(os.fsencode(name))) in names}
    excluded = set()
    if aliases:
        destination = r"[ \t]*(?:\r?\n[ \t]*)?(?:<[^<>\r\n]+>|(?:[^\s<>()]|\([^()\r\n]*\))+)"

        def link_title(left, right):
            """Allow line breaks within a paragraph and escaped delimiters."""
            content = rf'(?:\\[^\r\n]|[^{right}\\\r\n]|\\?\r?\n(?![ \t]*\r?\n))*'
            return re.escape(left) + content + re.escape(right)

        titles = "|".join(link_title(*pair) for pair in ('""', "''", "()"))
        title = rf"(?:(?:[ \t]*\r?\n[ \t]*|[ \t]+)(?:{titles}))?"
        link_text = re.sub(r"\r(?!\n)", "\n", text)
        inline = re.finditer(r"\]\(" + destination + title, link_text)
        references = re.finditer(r"^ {0,3}\[[^\[\]\r\n]+\]:" + destination + title + r"[ \t]*\r?$",
                                 link_text, re.MULTILINE)
        urls = re.finditer(r"\b(?:https?|file)://[^\s<>)]+", text, re.IGNORECASE)
        for links in (inline, references, urls):
            for link in links:
                excluded.update(m.span(2) for m in pattern.finditer(text, *link.span())
                                if m[2] in aliases)
    return {match[2] for match in pattern.finditer(text)
            if match[2] is not None and match.span(2) not in excluded}


def mentions_entry(content, name):
    return name in mentioned_entries(content, [name])


def versions(directory):
    result = {}
    for path in directory.glob("*.md"):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"refusing non-regular changelog file: {path}")
        result[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def check_base(directory, base, entry=None):
    expected = json.loads(base.read_text(encoding="utf-8"))
    if not isinstance(expected, dict) or not all(isinstance(v, str) for v in expected.values()):
        raise ValueError("invalid changelog snapshot")
    current = versions(directory)
    names = {entry, "README.md"} if entry else expected.keys() | current.keys()
    changed = sorted(name for name in names if expected.get(name) != current.get(name))
    if changed:
        raise ValueError("changelog conflict: changed since snapshot: " + ", ".join(changed) +
                         ". Take a new snapshot and rebuild the complete draft.")
    return current


def rebuild(draft, base):
    with changelog_lock() as directory:
        current = check_base(directory, base)
        content = read_draft(draft)
        entries = set(current) - {"README.md"}
        missing = sorted(entries - mentioned_entries(content, entries))
        if missing:
            raise ValueError("index draft is missing entries: " + ", ".join(missing) +
                             "; rebuild the complete draft and retry rebuild --index-draft")
        atomic_write(directory / "README.md", content)


def amend(name, draft, base):
    if Path(name).name != name or name == "README.md" or not name.endswith(".md"):
        raise ValueError("expected an existing entry basename")
    with changelog_lock() as directory:
        current = check_base(directory, base, name)
        if name not in current:
            raise ValueError("entry does not exist")
        atomic_write(directory / name, read_draft(draft))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("snapshot", help="record changelog versions before drafting")
    for action, help_text in (("generate", "allocate a new entry without overwriting"),
                              ("amend", "replace an explicitly selected existing entry")):
        sub = actions.add_parser(action, help=help_text)
        sub.add_argument("--entry-name", required=True, help="entry basename")
        sub.add_argument("--entry-draft", required=True, type=Path, help="private Markdown draft")
    sub = actions.add_parser("rebuild", help="publish a complete model-written index under lock")
    sub.add_argument("--index-draft", required=True, type=Path, help="private complete README draft")
    for action in ("amend", "rebuild"):
        actions.choices[action].add_argument("--base", required=True, type=Path,
                                             help="snapshot saved before drafting")
    args = parser.parse_args()
    try:
        if args.action == "generate":
            generate(args.entry_name, args.entry_draft)
        elif args.action == "snapshot":
            with changelog_lock() as directory:
                print(json.dumps(versions(directory), sort_keys=True))
        elif args.action == "amend":
            amend(args.entry_name, args.entry_draft, args.base)
        else:
            rebuild(args.index_draft, args.base)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
