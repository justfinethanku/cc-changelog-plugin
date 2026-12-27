from pathlib import Path
import runpy
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / "skills/commit/scripts/workflow.py"
mentions_entry = runpy.run_path(str(WORKFLOW))["mentions_entry"]


class IndexCoverageTests(unittest.TestCase):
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
