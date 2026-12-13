# TASK_TEMPLATE - every task follows this layout

## Goal
One sentence.

## Read first
PROGRESS.md, BUILD_CHEATSHEET.md, ROADMAP.md, and only the named sections of docs/ (by heading or line range). Never edit /docs; if a doc is unclear or contradicts the database, stop and ask.

## Out of scope
List what NOT to build in this task.

## Requirements
Numbered, concrete, each tied to a doc section.

## Tests
Run the full suite for the area touched. Show real output. Mark passed only if you ran it. Tests must not leave rows in the database (use rolled-back transactions) and must not sleep for real time.

## Done when
Numbered acceptance checks the user can verify.

## Finish
- Update PROGRESS.md (Last done / Next / Blockers; tick only what is truly finished; note any deviation).
- Work on a branch task-<id>-<name>; git add files by name (never -A, never .env); git commit.
- Show the exact git push command and ONE command the user can run to verify.
- Plain-English bullets: what now works, what the user must do, what you were unsure about.
- HIGH-risk task: end with "Please have this reviewed" listing the files to send.
