---
name: brain-efficiency
description: Use at session start, after updating the state file, when STATE.md feels long, or when looking for an old decision in a Markdown vault.
---

# brain-efficiency

Use the vault root as the working directory. The two Python 3.10+ scripts
are in this skill's `scripts/` directory.

## Read only what the task needs

1. Read `STATE.md` at session start.
2. If `index/<project>.md` exists for the current project, read it and follow
   the links relevant to the task. Skip other project indexes.
3. Open an archive note only when the task needs old information. Check the
   links under `## Archive` and search first, for example with
   `grep -n -i -F -- "search phrase" archive/*.md`. Read the matching section
   and use its date when citing an earlier decision.

## Update the state

Start each topic with `## ` and put the date in the heading as `YYYY-MM-DD`.
Mark finished headings with `[done]`. To request archival without changing a
heading, put `<!-- archive -->` on its own line. Put `<!-- pin -->` in any
section that must stay, including active work older than 14 days. Keep the
preamble short and leave the archive pointers intact.

## Check the size

After a substantial update or whenever the file feels long, preview the trim.

```sh
python "${CLAUDE_SKILL_DIR}/scripts/trim_state.py" STATE.md
```

`${CLAUDE_SKILL_DIR}` is the folder that contains this `SKILL.md` (for
example, `~/.claude/skills/brain-efficiency`), so if your agent does not expand
the variable, write that path instead.

Check the proposed headings. Pin any work still needed at session start and
preview again after editing. If the selection looks right, apply it.

```sh
python "${CLAUDE_SKILL_DIR}/scripts/trim_state.py" STATE.md --apply
```

The default limit is 150 lines. Use the same options for the preview and
the write. If a warning remains, review the largest sections with the user
before removing pins or changing the limit.

## Refresh the optional project index

Use `project: garden-planner` or `projects: [garden-planner, recipe-site]` in
the note's YAML frontmatter. After adding, moving or retagging notes, preview
and then rebuild the index from the vault root.

```sh
python "${CLAUDE_SKILL_DIR}/scripts/build_index.py" .
python "${CLAUDE_SKILL_DIR}/scripts/build_index.py" . --apply
```

Edit the source notes to correct an index entry. The files in `index/` are
generated from those notes.
