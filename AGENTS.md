# Sabzi Wala — Standing Agent Rules

1. Read `PROGRESS.md` and `BUILD_CHEATSHEET.md` first; open `/docs` sections by heading/line range only, never whole files.
2. Files in `/docs` are the source of truth; never rewrite them without asking.
3. One goal per task; no features outside the MVP cut-line (`docs/03_PRD_AND_MVP.md` §7.2).
4. Never claim a test passed unless you ran it and show real output.
5. Ask the user before acting if money, stock, or permissions rules are unclear.
6. Effort Calibration Rule — choose effort automatically and state it in one line:
   - **LOW:** docs, status updates, and merge housekeeping.
   - **MEDIUM (+ `Reviewer` ONLY, skip `Auditor`):** read/analytics, frontend UI, demo/hardening, or non-financial CRUD milestones.
   - **HIGH (+ `Reviewer` + `Auditor`):** ONLY for milestones touching money/COD settlements, stock locks, auth/RLS, migrations, or background concurrency.
   - **VERY HIGH:** only after two failures.
7. User is non-technical: explain in short plain-English bullets.
8. End every task by: updating `PROGRESS.md`, running `git add` + `git commit`, and showing the exact `git push` command plus one command the user can run to verify.

## Speed & scope rules (added Dec 2026)
9. Read `ROADMAP.md` and `TASK_TEMPLATE.md` at the start of every task. Follow the template structure.
10. Batch low-risk work into one task (see ROADMAP.md). Do not split endpoints into tiny tasks.
11. Skip every endpoint tagged `FYP Stretch` unless the user asks. The cut-line is `docs/03_PRD_AND_MVP.md` §7.2.
12. Work on a branch per task (`task-<id>-<name>`). Never commit to main. Never use `git add -A`; add files by name. Never commit `.env` or any file containing keys.
13. Self-validation gate (no external manual review):
    - Normal milestones: Architect -> Builder -> Reviewer -> Full `pytest` pass -> Mark `READY TO MERGE`.
    - HIGH-RISK areas (checkout/idempotency, stock reserve/restore, stock_mode lock, timers/worker, COD handover, disputes, account deletion, admin permission rules, any migration or RLS change): Architect -> Builder -> Reviewer -> Auditor -> Full `pytest` pass -> Only when BOTH Reviewer (`PASS`) and Auditor (`APPROVED_TO_MERGE`) succeed, mark `READY TO MERGE`. Do not merge to `main` yourself unless explicitly asked.
14. Low-risk tasks: decide small things yourself and note them in PROGRESS.md. Ask the user only when money, stock, or permission rules are unclear, a doc contradicts the database, or data would be deleted.
15. Tests: run the full suite for the area you touched and show real output. Never mark a test passed unless you ran it. Do not add tests that sleep for real time; mock the clock.
16. Fast milestone workflow & parallel tests (`pytest-xdist`):
    - Keep `Architect` plans under 60 lines (file-by-file checklist only — no prose summaries of unchanged files).
    - During Builder/Reviewer/Auditor fix iterations, ONLY run the current milestone's test file (`python -m pytest -n 4 --basetemp=E:\pytest_tmp tests/api/test_<milestone>.py`) plus `py_compile` / `cd backend; python -c "import app.main"`. Never run the full `tests/api tests/db tests/worker` suite during intermediate fix loops.
    - Run the full regression suite (`python -m pytest -n 4 --basetemp=E:\pytest_tmp tests/api tests/db tests/worker`) ONLY ONCE at the final gate after Reviewer (`PASS`) — and Auditor (`APPROVED_TO_MERGE`) for HIGH-risk milestones — succeed.
    - Keep all new tests `-n 4`-safe: generate fresh `uuid.uuid4()` for users/entities/slugs, never reuse `PERSISTENCE_TEST_USER_ID` (`00000000-0000-4000-8000-000000000001`), and never commit mutations to shared singleton rows (`platform_settings`).
17. Balanced Multi-Pool Model Routing (prioritize Claude/GPT pools while Gemini weekly quota is constrained):
    - **Architect / Planner (`architect`):** Claude / GPT top-tier reasoning model (Medium effort for CRUD/UI/demo; High effort only for DB locking, money, or concurrency).
    - **Builder / Executor (`builder` / `builder_write`):** Fast coding model in the Claude/GPT pool (e.g., Claude Sonnet / GPT Codex or high-efficiency coding tier) to preserve Gemini weekly quota.
    - **Reviewer (`reviewer`):** Cross-family model different from Builder (e.g., GPT if Builder is Claude, or Claude if Builder is Gemini) for independent defect detection.
    - **Auditor (`auditor`, HIGH-risk milestones only):** Top-tier Claude Opus / GPT reasoning model with High effort. Skip `Auditor` on MEDIUM/LOW milestones.