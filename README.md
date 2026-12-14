# brain-efficiency-2x

**Your agent reads about half as much at the start of every session, and no note is ever lost.**
On the example vault the startup state drops from 283 to 143 lines (about 2x smaller).

An AI coding agent that reads `STATE.md` at the start of every session pays
for the same finished work over and over. **brain-efficiency** moves whole Markdown
sections into dated notes and leaves a short list of links in their place.
The agent can search the archive when an old decision matters.

Here is the expected change for the [example vault](example-vault/STATE.md)
on 2026-04-15 with the default 150-line limit.

| What the agent reads at startup | Lines | Approx. tokens |
| --- | ---: | ---: |
| Original state | 283 | 2,150 |
| Trimmed state, including archive links | 143 | 1,140 |

The estimate uses four characters per token and LF line endings. Actual
token counts vary by model. Both tools run locally with Python 3.10+ and
the standard library. They make no network requests.

**Why not just delete old lines?** brain-efficiency verifies every move before
writing so no lines are lost. The dated notes keep your history searchable.

## Install

1. Check that `python --version` reports Python 3.10 or later.
2. Copy the entire [skill](skill/) folder as `.claude/skills/brain-efficiency/`
   in your project or `~/.claude/skills/brain-efficiency/` for all projects.
   Keep `SKILL.md` and its sibling `scripts/` directory together.
3. From the project root, preview a trim. These commands assume a project
   install and a vault named `vault/`. Adjust both paths to match your setup.

   ```sh
   python .claude/skills/brain-efficiency/scripts/trim_state.py vault/STATE.md
   ```

4. Review the proposed headings. Pin any active work you need to keep,
   preview again if you edited the file, then apply the trim. The last two
   commands preview and build the optional project index.

   ```sh
   python .claude/skills/brain-efficiency/scripts/trim_state.py vault/STATE.md --apply
   python .claude/skills/brain-efficiency/scripts/build_index.py vault
   python .claude/skills/brain-efficiency/scripts/build_index.py vault --apply
   ```

You can also run the scripts directly from this repository without Claude Code.

## Try the example

Run these commands from the repository root. The fixed date keeps the example
reproducible. The first command only prints the plan.

```sh
python skill/scripts/trim_state.py example-vault/STATE.md --today 2026-04-15
python skill/scripts/trim_state.py example-vault/STATE.md --today 2026-04-15 --apply
```

The second command changes the example vault. Eleven sections move to
`example-vault/archive/2026-04-15.md`. The old plotting rules stay pinned,
and the April 1 succession plan stays because it is exactly 14 days old.
Repeat the preview with the same date to see
`Under the limit (143/150 lines). Nothing to move.`

```sh
python skill/scripts/build_index.py example-vault
python skill/scripts/build_index.py example-vault --apply
```

Open `example-vault/index/garden-planner.md`. It links to the bed map, the
sowing intervals and the shared crop names. The recipe site also has three
notes. The untagged `STATE.md` appears in `_unsorted.md`. To find the old
reason for switching to horizontal strips, search the archive first.

```sh
grep -n -i -F "horizontal strips" example-vault/archive/*.md
```

## State file conventions

```md
# State
Read the current project's index before opening individual notes.

## Working rules
<!-- pin -->
Keep the planting rows in entrance order.

## 2026-04-14 Print preview
Check the page break at large type sizes.

## [done] Import trial
The preview highlighted both rejected rows.

## Sketches
<!-- archive -->
The first layout hid differences in row length.
```

- Everything before the first `## ` heading stays. Each such heading starts a
  section that includes its subheadings, blank lines and code. Headings inside
  backtick or tilde fences do not split a section.
- A section qualifies when its heading contains `[done]` in any letter case,
  its heading date is **more than** 14 days old, or it has a line containing
  only `<!-- archive -->`. Use one `YYYY-MM-DD` date in the heading. The first
  valid date is used. **An old date alone is enough**, even on unfinished work.
- A `<!-- pin -->` anywhere in a section overrides all three rules. Reserve
  `## Archive` and `<!-- brain-efficiency:pointers -->` for the generated links.
  The pin and archive comments count literally, even inside code examples.
  Use inline code when documenting the archive marker in a state file.

## How trimming works

```text
trim_state.py STATE_FILE [--max-lines N] [--max-bytes N] [--archive-dir DIR]
                         [--days N] [--today YYYY-MM-DD] [--apply]
```

By default nothing moves until the state exceeds 150 lines. An optional
UTF-8 byte limit can also trigger a trim. If the file fits, the script reports
line usage and, with `--max-bytes`, byte usage. Undated eligible sections go
first, then dated ones from oldest to newest. Ties keep file order. The script
stops as soon as both limits are met, counting the links and the blank line
before a new `## Archive` heading. If it runs out of eligible sections, a
warning names the largest remaining items.

The archive defaults to `archive/YYYY-MM-DD.md` beside the state file, using
the local date of the run. Each section gets a separate source comment.
Further trims on the same day append to the note and update one link. It
shows the total and the first five headings (up to 60 characters each),
followed by `+K more` for any remaining sections.

```md
## Archive
<!-- brain-efficiency:pointers -->
- [[archive/2026-04-15]] - 2 sections: [done] Import trial; Sketches
```

Use `--days` to change the age cutoff or `--today` to reproduce a particular
run. A successful preview, write or no-op exits with 0. A trim error exits
with 1.

## Optional project indexes

```text
build_index.py VAULT_DIR [--out-dir DIR] [--apply]
```

Start a note with a small YAML frontmatter block. For a single project use
`project: garden-planner`. A shared note can use an inline list.

```md
---
projects: [garden-planner, recipe-site]
description: Crop names shared by the board and recipe search
---
# Crop names
```

The indexer recognizes these single-line fields, including simple quoted
values. Use distinct, filename-safe project names. `README` and `_unsorted`
are reserved. It scans Markdown files recursively, skipping the output
directory, folders named `archive` and dot-prefixed folders. A custom archive
folder with a different name inside the vault will be scanned.

At session start, read `STATE.md` and the current project's index. Follow
individual links as needed. Search archived notes only for past work.

`index/README.md` lists projects and counts. Each project page has one
vault-relative link per note, sorted by path. Summaries use up to 100
characters from `description` or the first non-empty body line. If that
line is a Markdown heading, the summary omits the leading `#` marks.
Untagged notes go to `index/_unsorted.md`. Rebuild after adding, moving or
retagging notes. Unchanged pages keep their modification times. An empty
project drops out of the listing and its generated page loses its stale links.

## FAQ

**Is anything lost?**

Moved sections keep their original UTF-8 bytes, including whitespace and line
endings. The state keeps its leading BOM if present. Before writing, the
script verifies each copy and checks that every original line is still
accounted for, including duplicates, after allowing for the pointer update.
It replaces the archive first, then the state, using a temporary file beside
each target. If interrupted between writes, a section can exist in both
files. Check the day's note before retrying.

**How do I get an archived section back?**

Search the archive for a phrase or follow the dated link. Copy from the
section's `## ` heading to the next move comment or the end of the note.
Paste it above `## Archive` in the state and pin it if it still qualifies
for archival. Leaving the original in the archive keeps the history intact.

**How do I pin a section?**

Put `<!-- pin -->` just below its heading. Remove the comment when the
section can leave the startup file.

## Tests

Run `python -m unittest discover -s tests` from the repository root. The
tests create temporary vaults and leave the example untouched.

## License

[MIT](LICENSE)
