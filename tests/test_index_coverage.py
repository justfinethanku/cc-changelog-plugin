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
