# Sabzi Wala — Standing Agent Rules

1. Read `PROGRESS.md` and `BUILD_CHEATSHEET.md` first; open `/docs` sections by heading/line range only, never whole files.
2. Files in `/docs` are the source of truth; never rewrite them without asking.
3. One goal per task; no features outside the MVP cut-line (`docs/03_PRD_AND_MVP.md` §7.2).
4. Never claim a test passed unless you ran it and show real output.
5. Ask the user before acting if money, stock, or permissions rules are unclear.
6. Choose effort automatically and state it in one line:
   - LOW: setup/docs | MEDIUM: endpoints/screens | HIGH: migrations/locks/security | VERY HIGH: only after two failures.
7. User is non-technical: explain in short plain-English bullets.
8. End every task by: updating `PROGRESS.md`, running `git add` + `git commit`, and showing the exact `git push` command plus one command the user can run to verify.

# Autonomy
- Decide small things yourself (file names, library versions, test structure) and note them in PROGRESS.md.
- Ask the user ONLY if: money, stock, or permission rules are unclear; a doc contradicts the DB; a migration or RLS change is needed; or something would delete data.
- Work on a branch per task (task-<id>-<name>). Never commit to main. After the user's test run passes, the user merges.
- Show real test output. Mark a test "passed" only if you ran it.
- For HIGH-risk tasks (see list), finish with a section "Please have this reviewed" listing the files to send for review.