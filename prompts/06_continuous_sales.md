Continue working on the existing InventoryAgent repository
on the exercise-2 branch.

Implement Exercise 2, Task 2 only:
Sales continue over time.

Preserve all Exercise 1 functionality and the completed
Task 1 Gradio UI.

Before implementation:
- Check the current Git status.
- Inspect the existing database schema, migrations,
  inventory_tools.py, simulation clock functions,
  notebook, and tests.
- Inspect 002_inventory_seed.sql to understand the
  original base demand and weekday factors.
- Inspect inventory_receive_due in migration 003.
- Save this complete prompt as
  prompts/06_continuous_sales.md.

Requirements:

1. Create a new database migration implementing daily
   simulated sales when the clock advances.

   Never edit previously applied migrations.

2. Preserve the date convention:
   The simulation date represents "today, not yet sold".

   Moving the clock from day A to day B must process
   sales for days A through B-1.

3. For each processed day:
   - Receive deliveries due on that day before sales.
   - Calculate demand for every product using the exact
     original seed base amount and weekday factor.
   - Calculate actual sales as the minimum of demand
     and available stock.
   - Reduce inventory by actual sales.
   - Record the daily sales row for every product,
     including days with zero actual sales.
   - Record unmet demand separately.
   - Never allow negative stock.

4. Preserve the existing delivery behavior:
   Deliveries due on the destination date must be
   received, but that date's sales must not yet occur.

5. Make clock advancement atomic and safe against
   duplicate sales, duplicate delivery receipts,
   repeated requests, and partial failures.

6. Continue generating sales after March 15.
   Do not change the existing planning deadline.

7. Update scenario reset behavior so that simulated
   sales and unmet demand are correctly reset without
   corrupting historical seed data.

8. Ensure estimate_demand uses the 90 days before the
   current simulated date, including new simulated
   sales and excluding the current unsold day.

   Preserve the existing annotated-anomaly exclusion
   behavior.

   Document how stockouts affect demand estimation.
   Do not silently substitute unmet demand for actual
   sales unless required by the original specification.

9. Keep clock advancement and scenario reset as
   human-only controls. Do not expose arbitrary SQL
   or new simulation-control tools to the model.

10. Ensure the existing Gradio interface continues
    working with the updated simulation.

Required acceptance tests:

A. Reset a scenario with PAPER stock of 160 reams
   and no outstanding orders.

   Advance from March 1 to March 8, 2026.

   Verify PAPER daily sales:
   March 1: 20
   March 2: 22
   March 3: 20
   March 4: 20
   March 5: 22
   March 6: 24
   March 7: 12

   Total PAPER sales must equal 140.
   Remaining PAPER stock must equal 20.
   Verify one sales row per product per processed day.

B. Advance from March 8 to March 10.

   March 8 PAPER sales must equal 20.
   March 9 PAPER sales must equal 0.
   March 9 unmet PAPER demand must equal 22.
   Remaining PAPER stock must equal 0.

C. Verify that a delivery arriving on a given date
   is available for sales on that date.

D. Verify that sales continue beyond March 15.

E. Verify that estimate_demand on March 10 uses
   the preceding 90 days, including new sales.

F. Verify that advancing to the same date does not
   duplicate sales or deliveries.

G. Verify scenario reset restores the expected
   initial state.

H. Verify stock never becomes negative.

I. Run all previous tests. Update tests and notebook
   demonstrations that previously assumed no sales
   occurred when the clock advanced.

   Document exactly which expectations changed
   and why in the run log.

After implementation:
- Run python -m pytest -q.
- Regenerate the existing Colab notebook.
- Validate notebook structure, syntax, source sync,
  and cleared outputs.
- Verify the new migration using a disposable
  database when available.
- Update README and relevant documentation.
- Scan for exposed credentials.
- Report actual verification results and limitations.

Do not implement Tasks 3, 4, or 5.
Do not modify production data without authorization.
Do not push changes to GitHub yet.

Return:
- Files created and modified.
- New migration details.
- Explanation of the daily sales algorithm.
- Actual acceptance-test results.
- Old tests changed and the reasons.
- Total pytest results.
- Notebook validation results.
- Any remaining issues.
