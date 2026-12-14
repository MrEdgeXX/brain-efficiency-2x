#!/usr/bin/env python3
"""Move finished Markdown sections into a dated note. Preview by default."""

import argparse
import os
import re
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path


MARKER = "<!-- brain-efficiency:pointers -->"
MAX_POINTER_TITLES = 5
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")


def heading_date(title: str) -> date | None:
    """Use the first valid calendar date in a heading."""
    for value in re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", title):
        try:
            return date.fromisoformat(value)
        except ValueError:
            continue
    return None


@dataclass(eq=False)  # Identical sections are distinct occurrences.
class Section:
    title: str
    text: str
    stamp: date | None

    def movable(self, today: date, days: int) -> bool:
        if self.title == "Archive" or MARKER in self.text or "<!-- pin -->" in self.text:
            return False
        return (
            "[done]" in self.title.lower()
            or (self.stamp is not None and (today - self.stamp).days > days)
            or any(line.strip() == "<!-- archive -->" for line in self.text.splitlines())
        )


def split_sections(text: str) -> tuple[str, list[Section]]:
    """Find level-two headings outside backtick and tilde fences."""
    lines = text.splitlines(keepends=True)
    starts = []
    fence = ""
    for i, line in enumerate(lines):
        match = FENCE.match(line)
        if match:
            run, info = match.groups()
            if fence:
                if run.startswith(fence) and not info.strip():
                    fence = ""
            elif run[0] == "~" or "`" not in info:
                fence = run
        elif not fence and line.startswith("## "):
            starts.append(i)

    starts.append(len(lines))
    sections = []
    for start, end in zip(starts, starts[1:]):
        title = lines[start][3:].strip()
        sections.append(Section(title, "".join(lines[start:end]), heading_date(title)))
    return "".join(lines[:starts[0]]), sections


def terminated(text: str, newline: str) -> str:
    """Separate appended material without changing the existing text."""
    return text if not text or text.endswith("\n") else text + newline


def pointer_text(old: str, link: str, moved: list[Section], newline: str) -> str:
    """Update today's entry, retaining other days and any hand-written lines."""
    lines = terminated(old or "## Archive", newline).splitlines(keepends=True)
    if MARKER not in old:
        lines.insert(1, MARKER + newline)
    prefix = f"- [[{link}]] - "
    titles = []
    hidden = 0
    for i, line in enumerate(lines):
        if line.startswith(prefix):
            entry = line[len(prefix):].rstrip("\r\n")
            match = re.fullmatch(r"(\d+) sections?: (.*?)(?:; \+(\d+) more)?", entry)
            if not match:
                raise ValueError(f"Cannot update malformed archive entry for {link}")
            hidden = int(match[3] or 0)
            # Limit splits in case a heading itself contains a semicolon.
            visible = int(match[1]) - hidden
            titles = match[2].split("; ", visible - 1)
            break
    else:
        i = len(lines)

    count = len(titles) + hidden + len(moved)
    titles.extend(s.title[:60] for s in moved[:MAX_POINTER_TITLES])
    labels = titles[:MAX_POINTER_TITLES]
    if count > len(labels):
        labels.append(f"+{count - len(labels)} more")
    lines[i:i + 1] = [f"{prefix}{count} sections: {'; '.join(labels)}{newline}"]
    return "".join(lines)


def archive_text(old: str, source: str, day: str, moved: list[Section], newline: str) -> str:
    """Append each original section after its own provenance comment."""
    chunks = [old or f"# Archive for {day}{newline}"]
    for section in moved:
        if not chunks[-1].endswith("\n"):
            chunks.append(newline)
        chunks.extend((f"<!-- moved from {source} on {day} -->{newline}", section.text))
    return "".join(chunks)


def verify(original: str, state: str, old_pointer: str, pointer: str,
           moved: list[Section], addition: str) -> None:
    """Check verbatim copies in order and balance lines including duplicates."""
    restored = Counter(state.splitlines())
    restored.subtract(pointer.splitlines())
    restored.update(old_pointer.splitlines())
    offset = 0
    for section in moved:
        start = addition.find(section.text, offset)
        if start < 0:
            raise ValueError(f"Archive check failed for {section.title!r}")
        offset = start + len(section.text)
        restored.update(section.text.splitlines())
    if restored != Counter(original.splitlines()):
        raise ValueError("Line counts do not balance. No files written.")


def replace_file(path: Path, text: str) -> None:
    """Close the sibling temporary file before replacing the target on Windows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temp:
            temp.write(text.encode("utf-8"))
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def warn_large(state: str, by_lines: bool) -> None:
    """Rank the remaining sections by the limit that needs attention."""
    preamble, sections = split_sections(state)
    items = [(s.title, s.text) for s in sections]
    if preamble:
        items.append(("Preamble", preamble))
    sizes = [(title, len(body.splitlines()), len(body.encode("utf-8"))) for title, body in items]
    sizes.sort(key=lambda row: row[1] if by_lines else row[2], reverse=True)
    print("Warning: still over the limit. Largest pinned or current sections:")
    for title, lines, size in sizes[:3]:
        print(f"  - {title} ({lines} lines, {size} bytes)")


def trim(args: argparse.Namespace) -> None:
    """Plan a trim in memory, validate it, and optionally write both notes."""
    source = args.state_file.resolve(strict=True)
    raw = source.read_bytes().decode("utf-8")
    bom = "\ufeff" if raw.startswith("\ufeff") else ""
    original = raw[len(bom):]
    newline = "\r\n" if "\r\n" in original else "\n"
    day = args.today.isoformat()
    folder = args.archive_dir or source.parent / "archive"
    archive = folder / f"{day}.md"

    def over_limit(text: str) -> bool:
        return len(text.splitlines()) > args.max_lines or (
            args.max_bytes is not None and len((bom + text).encode("utf-8")) > args.max_bytes
        )

    if not over_limit(original):
        usage = f"{len(original.splitlines())}/{args.max_lines} lines"
        if args.max_bytes is not None:
            usage += f", {len(raw.encode('utf-8'))}/{args.max_bytes} bytes"
        print(f"Under the limit ({usage}). Nothing to move.")
        return

    state = original
    moved: list[Section] = []
    preamble, sections = split_sections(original)
    candidates = [s for s in sections if s.movable(args.today, args.days)]
    candidates.sort(key=lambda s: s.stamp or date.min)

    if candidates:
        if archive.is_symlink() or archive.resolve() == source:
            raise ValueError("Expected a separate archive note, not a link or the state file")
        link = Path(os.path.relpath(archive.with_suffix(""), source.parent)).as_posix()
        pointers = next((s for s in sections if s.title == "Archive"), None)
        old_pointer = pointers.text if pointers else ""
        kept = dict.fromkeys(sections)
        remaining = len(original.splitlines())
        for section in candidates:
            moved.append(section)
            del kept[section]
            remaining -= len(section.text.splitlines())
            # Skip rendering intermediate states that cannot possibly fit.
            if remaining > args.max_lines and section is not candidates[-1]:
                continue
            pointer = pointer_text(old_pointer, link, moved, newline)
            state = preamble + "".join(pointer if s is pointers else s.text for s in kept)
            if pointers is None:
                state = terminated(state, newline)
                if state and state.splitlines()[-1].strip():
                    # The generated separator belongs to the pointer for verify().
                    pointer = newline + pointer
                state += pointer
            if not over_limit(state):
                break

        existing = archive.read_bytes().decode("utf-8") if archive.exists() else ""
        updated = archive_text(existing, source.name, day, moved, newline)
        if not updated.startswith(existing):
            raise ValueError("Archive check failed. Existing content changed.")
        verify(original, state, old_pointer, pointer, moved, updated[len(existing):])
        if args.apply:
            replace_file(archive, updated)
            replace_file(source, bom + state)

    action = "Moved" if args.apply else "Dry run. Would move"
    print(f"{action} {len(moved)} sections" + (f" to {link}.md" if moved else ""))
    for section in moved:
        print(f"  - {section.title}")
    print(f"Lines: {len(original.splitlines())} -> {len(state.splitlines())}. "
          f"Approx. tokens: {round(len(original) / 4)} -> {round(len(state) / 4)}.")
    if over_limit(state):
        warn_large(state, len(state.splitlines()) > args.max_lines)


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(1, f"{self.prog}: {message}\n")


def main(argv: list[str] | None = None) -> int:
    """Run the command, returning 0 on success and 1 on error."""
    parser = Parser(description=__doc__)
    parser.add_argument("state_file", type=Path, metavar="STATE_FILE")
    parser.add_argument("--max-lines", type=int, default=150, help="line limit (default 150)")
    parser.add_argument("--max-bytes", type=int, help="additional UTF-8 byte limit")
    parser.add_argument("--archive-dir", type=Path, help="default: archive/ beside the state file")
    parser.add_argument("--days", type=int, default=14, help="age limit in days (default 14)")
    parser.add_argument("--today", default=date.today().isoformat(), metavar="YYYY-MM-DD")
    parser.add_argument("--apply", action="store_true", help="write the previewed changes")
    args = parser.parse_args(argv)
    if min(args.max_lines, args.max_bytes or 0, args.days) < 0:
        parser.error("limits and days must be non-negative")
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.today):
            parser.error("--today must use YYYY-MM-DD")
        args.today = date.fromisoformat(args.today)
        trim(args)
    except (OSError, ValueError) as error:
        print(f"{parser.prog}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
