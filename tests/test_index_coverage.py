from pathlib import Path
import runpy
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / "skills/commit/scripts/workflow.py"
workflow = runpy.run_path(str(WORKFLOW))
mentions_entry = workflow["mentions_entry"]
mentioned_entries = workflow["mentioned_entries"]


class IndexCoverageTests(unittest.TestCase):
    def test_rejected_prose_match_does_not_consume_the_next_filename(self):
        first = "vision notes.md"
        for other in ("notes.md", "notes.md (copy).md"):
            with self.subTest(other=other):
                names = {first, other}
                self.assertEqual(mentioned_entries(first.encode(), names), {first})
                draft = f"- {first}\n- Re\u0301vision {other}\n".encode()
                self.assertEqual(mentioned_entries(draft, names), names)

    def test_rejected_suffix_still_allows_a_shorter_name_at_the_same_position(self):
        short = "notes.md"
        phrase = "notes.md Cafe.md"
        names = {short, phrase}
        self.assertEqual(mentioned_entries(phrase.encode(), names), {phrase})
        for joiner in ("\u0301", "\u2011", "\u2060", r"\."):
            with self.subTest(joiner=joiner):
                draft = f"- {short} Cafe.md{joiner}old\n".encode()
                self.assertEqual(mentioned_entries(draft, names), {short})

    def test_percent_encoded_parts_do_not_separate_a_shorter_name(self):
        for longer in ("old%20fix.md", "old%2Dfix.md", "fix.md%20copy.md",
                       "fix.md%2dold.md", "fix.md.%C3%A9.md", r"fix.md\.%2Dold.md"):
            with self.subTest(longer=longer):
                link = f"[Other](./{longer})".encode()
                self.assertFalse(mentions_entry(link, "fix.md"))
                self.assertTrue(mentions_entry(link + b" __fix.md__", "fix.md"))

    def test_literal_percent_names_remain_distinct(self):
        names = {"fix.md", "fix.md%20copy.md", "fix.md copy.md", "fix.md%.md"}
        for literal in ("fix.md%20copy.md", "fix.md%.md"):
            with self.subTest(literal=literal):
                self.assertEqual(mentioned_entries(literal.encode(), names), {literal})
        self.assertTrue(mentions_entry(b"fix.md% complete", "fix.md"))

    def test_encoded_destinations_do_not_cover_literal_percent_names(self):
        cases = (
            ("tax rate.md", "tax%20rate.md", "[{0}](../changelog/{1})"),
            ("tax rate.md", "tax%20rate.md", "[{0}][proof]\n\n[proof]: ./{1}"),
            ("capacity(50%).md", "capacity(50%25).md", "[{0}](./{1})"),
            ("tax rate.md", "tax%20rate.md", "[{0}](https://example.org/repo/changelog/{1}?raw=1)"),
            ("tax rate.md", "tax%20rate.md", "[{0}][copy]\n\n[copy]: </old notes/{1}>"),
            ("tax rate.md", "tax%20rate.md", "{0} — https://example.org/archive/{1}"),
            ("tax rate.md", "tax%20rate.md", "{0} — <file:///archive/{1}>"),
            ("tax rate.md", "tax%20rate.md", "{0} and [index](./{1}/index.md)"),
            ("tax%20rate.md", "tax%2520rate.md", "[{0}](../folder/{1})"),
            ("tax rate.md", "tax%20rate.md", '[{0}][map]\n\n[map]: ./{1} "{1}"'),
            ("tax rate.md", "tax%20rate.md", "[{0}](./{1} '{1}')"),
            ("tax rate.md", "tax%20rate.md", '[{0}][map]\r\n\r\n[map]: ./{1}\r\n  "{1}"'),
            ("tax rate.md", "tax%20rate.md", '[{0}](./{1}\n  "See\n{1}")'),
            ("tax rate.md", "tax%20rate.md", r'[{0}](./{1} "the \"missing\" {1}")'),
        )
        for name, literal, row in cases:
            with self.subTest(row=row):
                names = {name, literal}
                draft = row.format(name, literal).encode()
                self.assertEqual(mentioned_entries(draft, names), {name})
                full = draft + f"\n\n- __{literal}__\n".encode()
                self.assertEqual(mentioned_entries(full, names), names)

        prose = b"[Tax]: tax%20rate.md and tax rate.md"
        names = {"tax rate.md", "tax%20rate.md"}
        self.assertEqual(mentioned_entries(prose, names), names)

    def test_backslash_at_end_of_title_line_does_not_expose_a_label(self):
        label, literal = "harbor plan.md", "harbor%20plan.md"
        names = {label, literal}
        url = f"https://example.invalid/notes/{literal}"
        for newline in ("\n", "\r\n", "\r"):
            title = f'"See chart\\{newline}{literal}"'
            for row in (f"[{label}]({url} {title})",
                        f"[{label}][q]{newline}{newline}[q]: {url} {title}"):
                with self.subTest(row=row):
                    self.assertEqual(mentioned_entries(row.encode(), names), {label})
                    full = row + f"{newline}{newline}- __{literal}__"
                    self.assertEqual(mentioned_entries(full.encode(), names), names)

    def test_link_query_and_fragment_allow_percent_escapes(self):
        for tail in ("?title=old%20copy", "#old%20copy", "?v=1#old%20copy"):
            with self.subTest(tail=tail):
                self.assertTrue(mentions_entry(f"[Entry](./fix.md{tail})".encode(), "fix.md"))

    def test_escaped_slug_punctuation_does_not_end_a_basename(self):
        name = "2026-12-27-0100-build.md"
        for suffix in (r"\_修正.md", r"\-旧.md", r"\.old.md", r".\_old.md",
                       r"\.\_old.md", "\\.\u0301old.md"):
            with self.subTest(suffix=suffix):
                self.assertFalse(mentions_entry((name + suffix).encode(), name))
                self.assertFalse(mentions_entry(f"__{name}__{suffix}".encode(), name))

    def test_escaped_prefix_is_not_emphasis_or_a_new_slug(self):
        for text in (r"\_fix.md_", r"old\__fix.md__", r"\\\_fix.md_",
                     r"old\_fix.md", r"old\-fix.md", r"old\.fix.md"):
            with self.subTest(text=text):
                self.assertFalse(mentions_entry(text.encode(), "fix.md"))
        for name in ("_fix.md", "-fix.md", ".fix.md"):
            with self.subTest(name=name):
                self.assertFalse(mentions_entry(("old\\" + name).encode(), name))
                self.assertTrue(mentions_entry(("\\" + name).encode(), name))

    def test_literal_backslashes_and_punctuation_preserve_real_mentions(self):
        for text in (r"\\_fix.md_", r"fix.md\\.old", r"fix.md\\_old", r"fix.md\\-old",
                     r"__fix.md__\.", r"__fix.md__\!", r"old\\__fix.md__"):
            with self.subTest(text=text):
                self.assertTrue(mentions_entry(text.encode(), "fix.md"))
        for literal in (r"fix.md\.old.md", r"old\_fix.md", r"\_fix.md"):
            with self.subTest(literal=literal):
                names = {"fix.md", literal, literal.replace("\\", "")}
                self.assertEqual(mentioned_entries(literal.encode(), names), {literal})

    def test_emphasis_wraps_an_exact_basename(self):
        name = "2026-12-27-0100-build.md"
        for marker in ("", "_", "__", "___"):
            with self.subTest(marker=marker):
                self.assertTrue(mentions_entry(f"- {marker}{name}{marker}.\n".encode(), name))

    def test_longer_names_and_unpaired_underscores_do_not_count(self):
        name = "2026-12-27-0100-build.md"
        for text in (f"revert-{name}", f"_revert-{name}_", f"older_{name}_", f"_{name}_copy",
                     f"_{name}", f"{name}_", f"__{name}_", f"_{name}_.bak"):
            with self.subTest(text=text):
                self.assertFalse(mentions_entry(text.encode(), name))

    def test_unicode_letters_do_not_separate_longer_filenames(self):
        name = "2027-04-11-1642-orchid.md"
        for short, longer in (("修正.md", "再修正.md"), (name, f"_{name}_.旧.md")):
            with self.subTest(longer=longer):
                link = f"- [Other entry](./{longer})".encode()
                self.assertTrue(mentions_entry(link, longer))
                self.assertFalse(mentions_entry(link, short))
                self.assertTrue(mentions_entry(f"«__{short}__»".encode(), short))

    def test_unicode_marks_do_not_separate_longer_filenames(self):
        short = "修正.md"
        for longer in (f"e\u0301{short}", f"{short}\u0301.md",
                       f"_{short}_\u20dd.old.md", f"_{short}_.\u093eold.md"):
            with self.subTest(longer=longer):
                link = f"[Other](./{longer})".encode()
                self.assertTrue(mentions_entry(link, longer))
                self.assertFalse(mentions_entry(link, short))
                self.assertTrue(mentions_entry(link + f" «__{short}__»".encode(), short))

    def test_unicode_connectors_do_not_separate_a_numbered_basename(self):
        name = "2026-12-27-1730-build-12.md"
        for joiner in ("\u2010", "\u2011", "\uff0d", "\uff3f",
                       "\u00ad", "\u200c", "\u200d", "\u2060"):
            for longer in (f"再掲{joiner}{name}", f"{name}{joiner}旧.md"):
                with self.subTest(longer=longer):
                    link = f"[Other](./{longer})".encode()
                    self.assertTrue(mentions_entry(link, longer))
                    self.assertFalse(mentions_entry(link, name))
        self.assertTrue(mentions_entry(f"\ufeff{name}—更新".encode(), name))
