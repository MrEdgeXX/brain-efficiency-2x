"""Exercise the trim_state command against disposable Markdown files."""

import codecs
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from skill.scripts import trim_state


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skill" / "scripts" / "trim_state.py"
TODAY = "2025-03-15"
MARKER = f"<!-- moved from state.md on {TODAY} -->".encode()


class TrimStateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.state = self.work / "state.md"
        self.note = self.work / "archive" / f"{TODAY}.md"

    def trim(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(SCRIPT), self.state.name,
             "--today", TODAY, *args],
            cwd=self.work,
            capture_output=True,
            encoding="utf-8",
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, status, output)
        return output

    def assert_unchanged(self, original):
        self.assertEqual(self.state.read_bytes(), original)
        self.assertEqual(list(self.work.iterdir()), [self.state])

    def test_at_or_below_default_limit_does_nothing(self):
        for lines in (2, 141, 150):
            with self.subTest(lines=lines):
                original = b"## [done] Finished\n" + b"detail\n" * (lines - 1)
                self.state.write_bytes(original)
                output = self.trim("--apply")
                self.assertEqual(output, f"Under the limit ({lines}/150 lines). Nothing to move.\n")
                self.assert_unchanged(original)

    def test_under_limit_preview_reports_utf8_bytes_including_bom(self):
        original = codecs.BOM_UTF8 + "\u03c0\n".encode()
        self.state.write_bytes(original)
        output = self.trim("--max-bytes", "6")
        self.assertEqual(output, "Under the limit (1/150 lines, 6/6 bytes). Nothing to move.\n")
        self.assert_unchanged(original)

    def test_dry_run_reports_plan_without_writing(self):
        original = b"## [done] Finished\n" + b"detail\n" * 150
        self.state.write_bytes(original)
        output = self.trim().lower()
        self.assertIn("lines", output)
        self.assertIn("token", output)
        self.assertIn("finished", output)
        self.assert_unchanged(original)

    def test_done_moved_verbatim_without_losing_lines_or_preamble(self):
        preamble = b"# State [done]\n<!-- archive -->\n\n"
        moved = b"## [DoNe] Finished\n\n### Detail\n" + b"  repeated  \n\titem\n" * 75
        current = b"## Current\nKeep this.\n"
        original = preamble + moved + current
        self.state.write_bytes(original)
        self.trim("--apply")
        state = self.state.read_bytes()
        note = self.note.read_bytes()
        self.assertTrue(state.startswith(preamble + current))
        self.assertNotIn(b"Finished\n\n### Detail", state)
        self.assertIn(moved, note)
        self.assertIn(MARKER, note)
        self.assertLess(note.index(MARKER), note.index(moved))
        remaining = Counter(state.splitlines()) + Counter(note.splitlines())
        self.assertFalse(Counter(original.splitlines()) - remaining)

    def test_only_dates_strictly_older_than_days_move(self):
        old = b"## Review 2025-02-28\nOld.\n"
        keep = (b"## 2025-03-01\nExactly 14 days.\n"
                b"## 2025-03-14\nRecent.\n"
                b"## Current\n2024-01-01 is in the body.\n")
        self.state.write_bytes(old + keep)
        self.trim("--max-lines", "1", "--apply")
        self.assertIn(old, self.note.read_bytes())
        self.assertIn(keep, self.state.read_bytes())

    def test_custom_days(self):
        section = b"## Review 2025-03-12\nThree days ago.\n"
        self.state.write_bytes(section)
        self.trim("--days", "2", "--max-lines", "1", "--apply")
        self.assertIn(section, self.note.read_bytes())

    def test_pinned_and_current_sections_stay_and_warning_names_them(self):
        original = (b"## [done] Protected\n<!-- pin -->\n<!-- archive -->\n"
                    b"## Pending\nKeep this too.\n")
        self.state.write_bytes(original)
        output = self.trim("--max-lines", "1", "--apply").lower()
        self.assert_unchanged(original)
        self.assertIn("warn", output)
        self.assertIn("protected", output)
        self.assertIn("pending", output)

    def test_fenced_headings_are_ignored(self):
        original = (b"## Current\n```md\n## [done] Example\n```\n"
                    b"~~~\n## 2020-01-01\n~~~\n")
        self.state.write_bytes(original)
        self.trim("--max-lines", "1", "--apply")
        self.assert_unchanged(original)

    def test_utf8_byte_limit_and_custom_archive_directory(self):
        section = ("## Summary\n<!-- archive -->\n" + "\u03c0" * 200 + "\n").encode()
        self.state.write_bytes(section)
        self.trim("--max-bytes", "300", "--archive-dir", "notes", "--apply")
        self.assertIn(section, (self.work / "notes" / self.note.name).read_bytes())
        self.assertLessEqual(self.state.stat().st_size, 300)
        self.assertIn(f"[[notes/{TODAY}]]", self.state.read_text(encoding="utf-8"))
        self.assertFalse(self.note.exists())

    def test_undated_first_and_ties_in_file_order(self):
        dated = b"## 2024-01-01\n" + b"dated\n" * 14
        first = b"## [done] First\n" + b"first\n" * 14
        second = b"## [done] Second\n" + b"second\n" * 14
        self.state.write_bytes(dated + first + second)
        self.trim("--max-lines", "40", "--apply")
        self.assertIn(first, self.note.read_bytes())
        self.assertIn(dated + second, self.state.read_bytes())

    def test_pointer_counts_toward_limit_and_oldest_dates_move_first(self):
        latest = b"## 2024-03-01\n" + b"latest\n" * 14
        middle = b"## 2024-02-01\n" + b"middle\n" * 14
        oldest = b"## 2024-01-01\n" + b"oldest\n" * 14
        self.state.write_bytes(latest + middle + oldest)
        # Removing one section leaves 30 lines plus a blank and three pointer lines.
        self.trim("--max-lines", "33", "--apply")
        self.assertIn(oldest, self.note.read_bytes())
        self.assertIn(middle, self.note.read_bytes())
        self.assertIn(latest, self.state.read_bytes())
        self.assertLessEqual(len(self.state.read_bytes().splitlines()), 33)

    def test_new_archive_has_one_blank_line_after_retained_text(self):
        moved = b"## [done] Finished\nBody.\n"
        kept = b"## Current\nKeep."
        for ending in (b"", b"\n", b"\n\n"):
            with self.subTest(ending=ending):
                self.state.write_bytes(moved + kept + ending)
                self.trim("--max-lines", "1", "--apply")
                self.assertTrue(self.state.read_bytes().startswith(kept + b"\n\n## Archive\n"))

    def test_second_run_is_idempotent_even_when_still_over_limit(self):
        self.state.write_bytes(b"## [done] Finished\nLast line without a newline")
        self.trim("--max-lines", "1", "--apply")
        state, note = self.state.read_bytes(), self.note.read_bytes()
        self.trim("--max-lines", "1", "--apply")
        self.assertEqual(self.state.read_bytes(), state)
        self.assertEqual(self.note.read_bytes(), note)

    def test_same_day_appends_and_merges_pointer(self):
        first = b"## First\n<!-- archive -->\nOne.\n"
        second = b"## Second\n<!-- archive -->\nTwo.\n"
        self.state.write_bytes(first)
        self.trim("--max-lines", "1", "--apply")
        before = self.note.read_bytes()
        self.state.write_bytes(second + self.state.read_bytes())
        self.trim("--max-lines", "1", "--apply")
        note = self.note.read_bytes()
        self.assertTrue(note.startswith(before))
        self.assertIn(first, before)
        self.assertIn(second, note[len(before):])
        self.assertEqual(note.count(MARKER), 2)
        state = self.state.read_text(encoding="utf-8")
        self.assertEqual(state.count("## Archive"), 1)
        self.assertEqual(state.count("<!-- brain-efficiency:pointers -->"), 1)
        link = f"[[archive/{TODAY}]]"
        self.assertEqual(state.count(link), 1)
        self.assertIn(f"- {link} - 2 sections: First; Second", state)

    def test_new_pointer_shows_only_the_first_five_headings(self):
        sections = "".join(f"## {title}\n<!-- archive -->\n" for title in "ABCDEFGHIJK")
        self.state.write_bytes(sections.encode())
        self.trim("--max-lines", "1", "--apply")
        state = self.state.read_text(encoding="utf-8")
        self.assertEqual(state.splitlines()[-1],
                         f"- [[archive/{TODAY}]] - 11 sections: A; B; C; D; E; +6 more")
        self.assertEqual(self.note.read_bytes().count(MARKER), 11)

    def test_uncapped_pointer_is_shortened_on_same_day_update(self):
        prefix = f"- [[archive/{TODAY}]] - "
        old = ("## Archive\n<!-- brain-efficiency:pointers -->\n"
               f"{prefix}7 sections: A; B; C; D; E; F; G\n")
        self.state.write_bytes(("## H\n<!-- archive -->\n" + old).encode())
        self.trim("--max-lines", "1", "--apply")
        state = self.state.read_text(encoding="utf-8")
        self.assertEqual(state.splitlines()[-1], prefix + "8 sections: A; B; C; D; E; +3 more")

    def test_same_day_pointer_crosses_cap_and_keeps_hidden_count(self):
        pointer = f"- [[archive/{TODAY}]] - "
        self.state.write_bytes(b"## Current\nKeep.\n")
        for batch, expected in (("ABCDE", "5 sections: A; B; C; D; E"),
                                ("F", "6 sections: A; B; C; D; E; +1 more"),
                                ("GH", "8 sections: A; B; C; D; E; +3 more")):
            with self.subTest(batch=batch):
                sections = "".join(f"## {title}\n<!-- archive -->\n" for title in batch)
                self.state.write_bytes(sections.encode() + self.state.read_bytes())
                self.trim("--max-lines", "1", "--apply")
                state = self.state.read_text(encoding="utf-8")
                self.assertEqual(state.count(pointer), 1)
                self.assertEqual(state.splitlines()[-1], pointer + expected)

    def test_crlf_and_utf8_bom_survive(self):
        keep = b"# State\r\n## Current\r\nKeep.\r\n"
        moved = b"## [done] Finished\r\nBody.\r\n"
        self.state.write_bytes(codecs.BOM_UTF8 + keep + moved)
        self.trim("--max-lines", "1", "--apply")
        state, note = self.state.read_bytes(), self.note.read_bytes()
        self.assertTrue(state.startswith(codecs.BOM_UTF8 + keep))
        self.assertIn(moved, note)
        for data in (state, note):
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_existing_pointer_keeps_its_position_and_other_entries(self):
        pointer = ("## Archive\n<!-- brain-efficiency:pointers -->\n"
                   "- [[archive/2025-03-10]] - 1 sections: Older\n")
        title = "[done] " + "x" * 75
        current = "## Current\nKeep this last."
        original = pointer + f"## {title}\nBody.\n" + current
        self.state.write_bytes(original.encode())
        self.trim("--max-lines", "1", "--apply")
        entry = f"- [[archive/{TODAY}]] - 1 sections: {title[:60]}\n"
        self.assertEqual(self.state.read_bytes(), (pointer + entry + current).encode())
        self.assertIn(title.encode(), self.note.read_bytes())

    def test_identical_sections_are_separate_copies(self):
        section = b"## [done] Same\nRepeated.\n"
        self.state.write_bytes(section * 2)
        self.trim("--max-lines", "1", "--apply")
        self.assertEqual(self.note.read_bytes().count(section), 2)
        self.assertIn(b"2 sections: [done] Same; [done] Same", self.state.read_bytes())

    def apply_in_process(self):
        errors = StringIO()
        args = [str(self.state), "--today", TODAY, "--max-lines", "1", "--apply"]
        with redirect_stderr(errors):
            self.assertEqual(trim_state.main(args), 1)
        return errors.getvalue()

    def test_incomplete_archive_aborts_before_any_write(self):
        original = b"## [done] Finished\nFirst.\nLast.\n"
        self.state.write_bytes(original)
        with patch.object(trim_state, "archive_text", return_value="## [done] Finished\nFirst.\n"):
            self.assertIn("Archive check failed", self.apply_in_process())
        self.assert_unchanged(original)

    def test_missing_duplicate_line_aborts_before_any_write(self):
        original = b"Repeated.\nRepeated.\n## [done] Finished\nBody.\n"
        self.state.write_bytes(original)
        _, sections = trim_state.split_sections(original.decode())
        with patch.object(trim_state, "split_sections", return_value=("Repeated.\n", sections)):
            self.assertIn("do not balance", self.apply_in_process())
        self.assert_unchanged(original)

    def test_interrupted_state_replace_leaves_both_copies(self):
        original = b"## [done] Finished\nBody.\n"
        self.state.write_bytes(original)
        replace = os.replace

        def interrupt(temp, target):
            self.assertEqual(Path(temp).parent, Path(target).parent)
            if target == self.state:
                raise OSError("interrupted")
            replace(temp, target)

        with patch.object(os, "replace", side_effect=interrupt):
            self.assertIn("interrupted", self.apply_in_process())
        self.assertEqual(self.state.read_bytes(), original)
        self.assertIn(original, self.note.read_bytes())
        self.assertCountEqual(self.work.iterdir(), [self.state, self.note.parent])
        self.assertEqual(list(self.note.parent.iterdir()), [self.note])

    def test_bad_arguments_are_errors(self):
        self.state.write_bytes(b"## Current\n")
        for options in (("--today", "2025-02-29"), ("--days", "-1"), ("--max-lines", "x")):
            with self.subTest(options=options):
                self.trim(*options, "--apply", status=1)
                self.assert_unchanged(b"## Current\n")

    def test_missing_input_is_an_error(self):
        self.trim("--apply", status=1)
        self.assertEqual(list(self.work.iterdir()), [])
