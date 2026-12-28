"""Exercise changelog publication failures using a temporary filesystem and no Git."""

from contextlib import redirect_stdout
import errno
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import DEFAULT, patch
from urllib.parse import quote


SCRIPT = Path(__file__).resolve().parents[1] / "skills/commit/scripts/workflow.py"
spec = spec_from_file_location("workflow", SCRIPT)
workflow = module_from_spec(spec)
spec.loader.exec_module(workflow)


class ChangelogRecoveryTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        root = Path(sandbox.name)
        paths = patch.object(workflow, "git_path", return_value=root)
        paths.start()
        self.addCleanup(paths.stop)

        self.directory = root / "changelog"
        self.directory.mkdir()
        self.entry = self.directory / "2026-12-01-1200-fix.md"
        self.index = self.directory / "README.md"
        self.entry.write_bytes(b"# Original entry\n")
        self.index.write_bytes(f"# Index\n{self.entry.name}\n".encode())
        self.draft = root / "draft"
        self.draft.write_bytes(b"# New text\r\n")
        self.base = root / "base"
        self.snapshot()

    def snapshot(self):
        self.base.write_text(json.dumps(workflow.versions(self.directory)), encoding="utf-8")

    def assert_unchanged(self):
        self.assertCountEqual(self.directory.iterdir(), [self.entry, self.index])
        self.assertEqual(self.entry.read_bytes(), b"# Original entry\n")
        self.assertEqual(self.index.read_bytes(), f"# Index\n{self.entry.name}\n".encode())

    def test_rebuild_rejects_longer_unicode_name_and_retries_without_resnapshot(self):
        longer = self.directory / ("e\u0301" + self.entry.name)
        longer.write_bytes(b"# Second entry\n")
        saved = f"# Original\r\n{self.entry.name}\r\n{longer.name}\r\n".encode()
        self.index.write_bytes(saved)
        self.snapshot()
        partial = f"- [Other](./{longer.name})\r\n".encode()
        self.draft.write_bytes(partial)
        with self.assertRaisesRegex(ValueError, "index draft is missing entries") as error:
            workflow.rebuild(self.draft, self.base)
        self.assertIn(self.entry.name, str(error.exception))
        self.assertEqual(self.index.read_bytes(), saved)

        corrected = partial + f"- __{self.entry.name}__\r\n".encode()
        self.draft.write_bytes(corrected)
        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), corrected)

    def test_escaped_link_label_cannot_cover_a_missing_entry(self):
        name = self.entry.name
        longer = self.directory / f"__{name}__.old.md"
        longer.write_bytes(b"# Older entry\n")
        saved = f"# Index\n- {name}\n- {longer.name}\n".encode()
        self.index.write_bytes(saved)
        self.snapshot()

        partial = f"- [__{name}__\\.old.md](./{longer.name})\r\n".encode()
        self.draft.write_bytes(partial)
        with self.assertRaisesRegex(ValueError, "index draft is missing entries") as error:
            workflow.rebuild(self.draft, self.base)
        self.assertIn(name, str(error.exception))
        self.assertNotIn(longer.name, str(error.exception))
        self.assertEqual(self.index.read_bytes(), saved)

        corrected = partial + f"- «__{name}__»\r\n".encode()
        self.draft.write_bytes(corrected)
        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), corrected)

    def test_encoded_copy_destination_cannot_cover_a_missing_entry(self):
        name = self.entry.name
        copy = self.directory / f"{name} (copy).md"
        copy.write_bytes(b"# Copy\n")
        partial = f"- [{copy.name}](./{name}%20%28copy%29.md)\r\n".encode()
        saved = partial + f"- {name}\r\n".encode()
        self.index.write_bytes(saved)
        self.snapshot()

        self.draft.write_bytes(partial)
        with self.assertRaisesRegex(ValueError, "index draft is missing entries") as error:
            workflow.rebuild(self.draft, self.base)
        self.assertIn(name, str(error.exception))
        self.assertNotIn(copy.name, str(error.exception))
        self.assertEqual(self.index.read_bytes(), saved)

        corrected = partial + f"- __{name}__\r\n".encode()
        self.draft.write_bytes(corrected)
        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), corrected)

    def test_encoded_destination_does_not_cover_a_literal_sibling_on_retry(self):
        first = self.entry.rename(self.directory / f"{self.entry.stem} #2.md")
        sibling = self.directory / quote(first.name)
        sibling.write_bytes(b"# Separate entry\n")

        def link(entry):
            return f"- [{entry.name}](./{quote(entry.name)})\r\n".encode()

        partial = link(first)
        complete = partial + link(sibling)
        saved = b"# Saved\r\n" + complete
        self.index.write_bytes(saved)
        self.snapshot()
        self.draft.write_bytes(complete)
        with patch.object(workflow.os, "replace", side_effect=InterruptedError()):
            with self.assertRaises(InterruptedError):
                workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), saved)

        self.draft.write_bytes(partial)
        with self.assertRaises(ValueError) as error:
            workflow.rebuild(self.draft, self.base)
        self.assertEqual(str(error.exception), f"index draft is missing entries: {sibling.name}"
                         "; rebuild the complete draft and retry rebuild --index-draft")
        self.assertEqual(self.index.read_bytes(), saved)

        self.draft.write_bytes(complete)
        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), complete)

    def test_copied_local_link_does_not_cover_encoded_sibling(self):
        entry = self.entry.rename(self.directory / "crème-東京.md")
        sibling = self.directory / quote(entry.name)
        sibling.write_bytes(b"# Independent entry\n")
        for target in (entry.as_uri(), quote(str(entry))):
            with self.subTest(target=target):
                partial = f"- [{entry.name}]({target})\n".encode()
                complete = partial + f"- [{sibling.name}]({sibling.as_uri()})\n".encode()
                saved = b"# Saved\n" + complete
                self.index.write_bytes(saved)
                self.snapshot()
                self.draft.write_bytes(partial)
                with self.assertRaisesRegex(ValueError, "index draft is missing entries") as error:
                    workflow.rebuild(self.draft, self.base)
                self.assertIn(sibling.name, str(error.exception))
                self.assertEqual(self.index.read_bytes(), saved)

                self.draft.write_bytes(complete)
                workflow.rebuild(self.draft, self.base)
                self.assertEqual(self.index.read_bytes(), complete)

    def test_one_saved_basename_never_counts_for_two_entries(self):
        longer = self.directory / f"revert—{self.entry.name}"
        extension = self.directory / f"{self.entry.name}—notes.md"
        for entry in (longer, extension):
            entry.write_bytes(b"# Detail\n")
        self.snapshot()
        saved = self.index.read_bytes()
        partial = f"- {longer.name}\n- [{extension.name}](./{extension.name})\n"
        self.draft.write_text(partial, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "index draft is missing entries"):
            workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), saved)
        corrected = (partial + f"- __{self.entry.name}__—original\n").encode()
        self.draft.write_bytes(corrected)
        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), corrected)

    def test_rebuild_requires_a_separate_mention_of_the_allocated_collision(self):
        output = StringIO()
        with redirect_stdout(output):
            workflow.generate(self.entry.name, self.draft)
        collision = Path(output.getvalue().strip()).name
        self.assertEqual(collision, "2026-12-01-1200-fix-1.md")
        longer = self.directory / f"2026-12-01-1215-revert\u2011{collision}"
        longer.write_bytes(b"# Revert\n")
        partial = f"- {self.entry.name}\n- [Revert](./{longer.name})\n".encode()
        saved = partial + f"- {collision}\n".encode()
        self.index.write_bytes(saved)
        self.snapshot()

        self.draft.write_bytes(partial)
        with self.assertRaisesRegex(ValueError, "index draft is missing entries") as error:
            workflow.rebuild(self.draft, self.base)
        self.assertIn(collision, str(error.exception))
        self.assertEqual(self.index.read_bytes(), saved)

        corrected = partial + f"- [Second](./{collision})\n".encode()
        self.draft.write_bytes(corrected)
        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), corrected)

    def test_generate_sync_failure_leaves_the_requested_name_free(self):
        name = "2026-12-01-1400-new.md"
        output = StringIO()
        error = OSError(errno.ENOSPC, "entry sync failed")
        with redirect_stdout(output), patch.object(workflow.os, "fsync", side_effect=error):
            with self.assertRaisesRegex(OSError, "entry sync failed"):
                workflow.generate(name, self.draft)
        self.assertEqual(output.getvalue(), "")
        self.assert_unchanged()

        with redirect_stdout(output):
            workflow.generate(name, self.draft)
        self.assertEqual(output.getvalue(), f"changelog/{name}\n")
        self.assertEqual((self.directory / name).read_bytes(), b"# New text\r\n")

    def test_blank_drafts_do_not_allocate_or_erase_an_entry(self):
        output = StringIO()
        for blank in (b"", b" \t\r\n", "\ufeff\u00a0".encode()):
            self.draft.write_bytes(blank)
            with self.subTest(action="generate", blank=blank), redirect_stdout(output):
                with self.assertRaisesRegex(ValueError, "blank"):
                    workflow.generate(self.entry.name, self.draft)
                self.assertEqual(output.getvalue(), "")
                self.assert_unchanged()
            with self.subTest(action="amend", blank=blank):
                with self.assertRaisesRegex(ValueError, "blank"):
                    workflow.amend(self.entry.name, self.draft, self.base)
                self.assert_unchanged()
        retry = b"  # Amended entry\r\n"
        self.draft.write_bytes(retry)
        workflow.amend(self.entry.name, self.draft, self.base)
        self.assertEqual(self.entry.read_bytes(), retry)

    def test_blank_index_draft_keeps_the_introduction_even_without_entries(self):
        self.entry.unlink()
        introduction = b"# Project changes\n"
        self.index.write_bytes(introduction)
        self.snapshot()
        for blank in (b"", b" \t\r\n", "\ufeff\u00a0".encode()):
            with self.subTest(blank=blank):
                self.draft.write_bytes(blank)
                with self.assertRaisesRegex(ValueError, "blank"):
                    workflow.rebuild(self.draft, self.base)
                self.assertEqual(self.index.read_bytes(), introduction)
        retry = b"# New introduction\r\n"
        self.draft.write_bytes(retry)
        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), retry)

    def test_generate_stops_on_io_error_after_a_name_collision(self):
        output = StringIO()
        error = OSError(errno.EIO, "link failed")
        with redirect_stdout(output), patch.object(
                workflow.os, "link", wraps=workflow.os.link, side_effect=[DEFAULT, error, DEFAULT]):
            with self.assertRaisesRegex(OSError, "link failed"):
                workflow.generate(self.entry.name, self.draft)
        self.assertEqual(output.getvalue(), "")
        self.assert_unchanged()

        with redirect_stdout(output):
            workflow.generate(self.entry.name, self.draft)
        retry = self.directory / "2026-12-01-1200-fix-1.md"
        self.assertEqual(output.getvalue(), f"changelog/{retry.name}\n")
        self.assertEqual(retry.read_bytes(), b"# New text\r\n")
        self.assertEqual(self.entry.read_bytes(), b"# Original entry\n")

    def test_amend_sync_failure_preserves_entry_for_same_snapshot_retry(self):
        error = OSError(errno.ENOSPC, "amend sync failed")
        with patch.object(workflow.os, "fsync", side_effect=error):
            with self.assertRaisesRegex(OSError, "amend sync failed"):
                workflow.amend(self.entry.name, self.draft, self.base)
        self.assert_unchanged()

        workflow.amend(self.entry.name, self.draft, self.base)
        self.assertEqual(self.entry.read_bytes(), b"# New text\r\n")

    def test_rebuild_replace_failure_preserves_index_for_same_snapshot_retry(self):
        updated = f"# Revised index\r\n{self.entry.name}\r\n".encode()
        self.draft.write_bytes(updated)
        error = OSError(errno.EIO, "index replace failed")
        with patch.object(workflow.os, "replace", side_effect=error):
            with self.assertRaisesRegex(OSError, "index replace failed"):
                workflow.rebuild(self.draft, self.base)
        self.assert_unchanged()

        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), updated)

    def test_rebuild_detects_entry_deleted_since_snapshot_then_accepts_refresh(self):
        removed = self.directory / "2026-12-01-1230-revert.md"
        removed.write_bytes(b"# Temporary entry\n")
        self.snapshot()
        self.draft.write_bytes(f"{self.entry.name}\n{removed.name}\n".encode())
        removed.unlink()

        with self.assertRaisesRegex(ValueError, "changelog conflict") as failure:
            workflow.rebuild(self.draft, self.base)
        self.assertIn(removed.name, str(failure.exception))
        self.assert_unchanged()

        self.snapshot()
        updated = f"# Current index\n{self.entry.name}\n".encode()
        self.draft.write_bytes(updated)
        workflow.rebuild(self.draft, self.base)
        self.assertEqual(self.index.read_bytes(), updated)


if __name__ == "__main__":
    unittest.main()
