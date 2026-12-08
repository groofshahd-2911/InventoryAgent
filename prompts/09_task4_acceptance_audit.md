Continue working on the exercise-2 branch.

Task 4 is not fully accepted yet.

All 44 automated tests passed, but the explicit
Exercise 2 acceptance requirement D was not satisfied.

Expected:
- Supplier: West Office Supply
- Product: PAPER
- Quantity: 520 reams
- Total cost: $2,937

Actual:
- Quantity: 190 reams
- Total cost: $1,082

A separate quote for 520 reams returned $2,912.

Investigate and resolve this discrepancy before
implementing Task 5.

Save this complete prompt as:
prompts/09_task4_acceptance_audit.md.

1. Compare the original Exercise 1 implementation
   on main with the current exercise-2 branch.

2. Run the original disruption scenario using the
   original Exercise 1 implementation in an isolated
   disposable database.

3. Run the equivalent scenario with the current
   Exercise 2 implementation.

4. Compare the following values side by side:

   - Initial PAPER stock.
   - Historical daily sales.
   - Estimated daily demand.
   - Demand estimation window.
   - Annotated anomaly exclusions.
   - Planning horizon.
   - Deadline coverage formula.
   - Safety stock.
   - Reorder point.
   - EOQ calculation.
   - Pack size and rounding.
   - Supplier lead times.
   - North's reported delay.
   - West's unit price.
   - Quantity discounts.
   - Supplier minimum order.
   - Shipping charges.
   - Ordering fee.
   - Available budget.
   - Final recommended quantity.
   - Total order cost.

5. Provide the full calculation explaining why
   the current planner recommends 190 units
   instead of 520.

6. Investigate the $25 difference between the
   expected $2,937 and the quoted $2,912 for
   520 units.

   Determine whether an ordering fee, shipping
   charge, or another fixture difference explains
   this discrepancy.

   Do not assume the cause without evidence.

7. Inspect available original exercise materials,
   repository history, migrations, README,
   scenarios.md, and previous prompts to identify
   the intended fixture.

8. Verify whether Task 4 introduced a regression
   when there are no outstanding sent orders.

9. If a genuine calculation bug or regression is
   identified, fix it and add regression tests.

10. If the discrepancy is caused by different
    seed data between Exercise 1 and Exercise 2,
    document the exact differences.

    Do not silently modify historical sales,
    invent supplier prices, add arbitrary fees,
    or hardcode the expected quantity.

    If authoritative exercise fixture data is
    missing, identify exactly what data is needed
    from the lecturer.

11. Add an acceptance test for the lecturer's
    expected 520 units and $2,937 result.

    If it cannot pass because authoritative
    fixture data is missing, report it explicitly
    as an unresolved acceptance requirement.

12. Preserve the completed functionality from
    Tasks 1, 2, 3, and 4.

After any implementation changes:
- Run python -m pytest -q.
- Regenerate the Colab notebook.
- Validate structure, syntax, source synchronization,
  and cleared outputs.
- Update the README run log.
- Scan for exposed credentials.

Do not implement Task 5 yet.
Do not modify production data.
Do not edit previously applied migrations.
Do not push to GitHub.

Return:
- Root cause of the quantity discrepancy.
- Root cause of the cost discrepancy.
- Original versus current calculation table.
- Whether a regression exists.
- Changes made, if any.
- Actual acceptance-test results.
- Total pytest results.
- Remaining blockers.
