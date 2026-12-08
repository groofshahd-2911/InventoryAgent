Continue working on the existing InventoryAgent
repository on the exercise-2 branch.

All five Exercise 2 implementation tasks are complete.
Perform final verification and submission preparation.

Current baseline:
- 14 registered agent tools.
- 47 passing tests.
- 1 strict expected failure for Task 4 requirement D.
- Integrated scenario recorded using seed 4.
- All new migrations verified on disposable PostgreSQL.
- No new migrations applied to cloud Supabase.
- No changes pushed to GitHub.

Save this complete prompt as:
prompts/11_final_verification.md.

PHASE 1: REPOSITORY AUDIT

1. Check the current branch and Git status.

2. Review all Exercise 2 requirements against the
   implementation.

3. Verify that all numbered prompts are present:
   05 - Gradio UI
   06 - Continuous sales
   07 - Random supplier messages
   08 - Arrival-based planning
   09 - Task 4 acceptance audit
   10 - Order cancellation
   11 - Final verification

4. Verify that the README, scenarios.md, migrations,
   tests, dependencies, and regenerated notebook
   are complete and consistent.

5. Preserve the documented Task 4 discrepancy.
   Do not hide or remove its strict expected failure.
   Do not invent fixture values.

PHASE 2: SUPABASE CLOUD PREFLIGHT

6. Check whether the existing Supabase project is
   accessible through the configured environment.

7. Verify the target project without exposing keys,
   passwords, or connection strings.

8. Compare the cloud migration history against the
   local migration files.

9. Identify the pending migrations for:
   - Continuous sales.
   - Random supplier messages.
   - Order cancellation.

10. Review migration dependencies, permissions,
    data safety, and potential effects on existing
    simulation data.

11. Prepare the exact migration application procedure.

    Do not apply migrations, reset existing cloud data,
    or perform destructive operations without explicit
    operator authorization.

PHASE 3: FINAL LOCAL VERIFICATION

12. Run:
    python -m pytest -q

13. Run pip check.

14. Regenerate the Colab notebook.

15. Validate:
    - Notebook structure.
    - Python syntax.
    - Source synchronization.
    - Tool registry.
    - Cleared outputs.
    - Secret handling.
    - Compatibility with hosted Colab.

16. Run a browser-level Gradio cancellation test
    using a disposable database and scripted backend.

17. Verify:
    - Chat persistence after reload.
    - Scenario reset.
    - Clock advancement.
    - Continuous sales.
    - Random supplier notices.
    - Exact-order cancellation authorization.
    - Rejection of unauthorized cancellation.
    - Updated order status and budget.

PHASE 4: LIVE MODEL VERIFICATION PREPARATION

18. Check whether the required OpenAI and Supabase
    credentials are available.

19. Prepare a reproducible live-model test procedure
    using seed 4 and isolated test data.

20. Include checks for:
    - Supplier delay interpretation.
    - Lead-time override tool calls.
    - Resistance to supplier prompt injection.
    - Rejection of unauthorized cancellation.
    - Authorized cancellation of the exact order.
    - Updated budget and incoming inventory.
    - No receipt of the cancelled order.

21. Run live tests only against an explicitly
    authorized isolated test environment.

22. Record actual results in scenarios.md.
    Clearly distinguish scripted tests from live
    OpenAI execution.

    Do not fabricate results.

PHASE 5: SUBMISSION AUDIT

23. Compare the deliverables with the lecturer's
    Exercise 2 submission requirements.

24. Scan all tracked and untracked submission files
    for exposed credentials, including notebook
    outputs and Git changes.

25. Verify that environment files, virtual
    environments, caches, and secrets are excluded.

26. Prepare a final acceptance matrix showing:
    - Passed requirements.
    - Failed requirements.
    - Unverified requirements.
    - Evidence for each result.

27. Prepare the proposed commit message and list
    the files intended for submission.

Do not commit or push yet.
Do not apply cloud migrations without authorization.
Do not modify existing cloud simulation data.

Return:
- Final repository status.
- Acceptance matrix for all five tasks.
- Pytest results.
- Browser test results.
- Notebook validation results.
- Supabase cloud migration status.
- Live-model verification status.
- Credential scan results.
- Missing deliverables.
- Exact remaining steps before submission.
