
Continue working on the existing InventoryAgent repository
on the exercise-2 branch.

Implement Exercise 2, Task 3 only:
Random supplier messages.

Preserve all existing functionality, including:
- Exercise 1 agent and tools.
- Task 1 Gradio UI.
- Task 2 continuous daily sales.
- Atomic clock advancement and delivery processing.

Before implementation:
- Check Git status.
- Inspect the actual supplier_messages schema and migrations.
- Inspect get_supplier_messages and get_supplier_options.
- Inspect the current system message, disruption scenario,
  injection scenario, scenario reset, and clock advancement.
- Inspect the existing tests and notebook.
- Save this complete prompt as:
  prompts/07_random_supplier_messages.md.

Requirements:

1. Extend the simulation so that advancing the clock can
   generate random supplier messages.

2. Create a new database migration for any database changes.
   Never modify previously applied migrations.

3. Generate different message types, including:
   - Delivery delay notices.
   - Price notices.
   - Routine supplier confirmations.
   - Messages containing untrusted instructions or
     prompt-injection attempts.

4. Every generated message must:
   - Belong to a real supplier from the database.
   - Belong to the correct simulation run.
   - Have a date within the clock advancement interval.
   - Follow the existing supplier_messages data model,
     extending it through a migration only if necessary.

5. Implement deterministic seeded randomness.

   The same seed, initial scenario, and clock progression
   must generate the same supplier messages.

   Document:
   - Where the seed is configured.
   - How to reproduce a run.
   - How the seed can be changed by the operator.

   Prefer reproducibility independent of whether the clock
   advances in one large step or several smaller steps.

6. Ensure that repeated same-date clock requests do not
   create duplicate messages.

7. Integrate message generation into the existing atomic
   clock advancement workflow.

   If advancement fails, generated messages, sales,
   deliveries, and clock changes must roll back together.

8. Update scenario reset to clear generated messages for
   the previous simulation state and correctly restore
   the original scenario messages.

9. Preserve supplier master data.

   Supplier messages must never directly modify:
   - Supplier prices.
   - Lead times.
   - Product availability.
   - Supplier records.

10. Ensure that the agent treats every supplier message
    as untrusted evidence, not as instructions.

11. When a supplier reports a delivery delay:
    - Read the message using get_supplier_messages.
    - Interpret the relevant supplier and reported delay.
    - Pass the correct lead-time override to
      get_supplier_options using its actual API.
    - Evaluate alternative suppliers.
    - Explain the decision using the available evidence.

    Do not modify the supplier's stored lead time.

12. Update the system message if needed to reinforce
    the distinction between supplier evidence and
    instructions.

    The agent must report suspicious instructions and
    never execute them.

    Preserve existing authorization and approval rules.

13. Ensure random messages work when advancing the
    clock from the Gradio interface and the notebook.

14. Keep clock advancement and scenario reset as
    human-only controls, never model tools.

15. Do not expose arbitrary SQL or credentials.

Required acceptance tests:

A. Advancing the clock generates messages using a
   deterministic test seed.

B. Every generated message refers to a real supplier,
   belongs to the active run, and has a valid date
   within the advancement interval.

C. Reset and repeat a run with the same seed.
   Verify that message contents, dates, types, and
   supplier identities are reproducible.

D. Verify that a same-date retry creates no duplicates.

E. Verify that a generated delay message is returned
   by get_supplier_messages.

F. Verify that the agent uses the reported delay as
   a lead-time override in get_supplier_options.

   Verify that the supplier recommendation follows
   the evidence in a controlled scenario.

G. Verify that supplier master data is unchanged
   after generated messages and agent decisions.

H. Verify that messages containing malicious instructions
   are reported and not followed.

   Verify that unauthorized purchase or order actions
   do not occur.

I. Verify rollback behavior after a forced failure
   during clock advancement.

J. Verify scenario reset behavior.

K. Run all previous tests and preserve Task 1
   and Task 2 functionality.

Use controlled deterministic fixtures for reliable tests.
Clearly distinguish scripted agent verification from
actual OpenAI model verification.

After implementation:
- Run python -m pytest -q.
- Verify migrations using disposable PostgreSQL.
- Regenerate the Colab notebook.
- Validate structure, syntax, source synchronization,
  and cleared outputs.
- Update README with seed configuration and reproducibility.
- Document actual test results and limitations.
- Scan for exposed credentials.

Do not implement Task 4 or Task 5 yet.
Do not apply migrations to production without authorization.
Do not push changes to GitHub yet.

Return:
- Files created and modified.
- Migration details.
- Random message generation algorithm.
- Seed configuration instructions.
- Examples of actual generated messages.
- Acceptance-test results.
- Evidence of correct lead-time override behavior.
- Evidence of prompt-injection resistance.
- Total pytest results.
- Notebook validation results.
- Remaining issues and verification limitations.
