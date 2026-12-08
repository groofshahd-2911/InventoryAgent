
Continue working on the existing InventoryAgent repository
on the exercise-2 branch.

Implement Exercise 2, Task 4 only:
Orders count from the day they arrive.

Preserve all existing functionality, including:
- Exercise 1 agent and tools.
- Task 1 Gradio UI.
- Task 2 continuous sales.
- Task 3 random supplier messages.
- Seeded reproducibility and atomic clock advancement.

Before implementation:
- Check Git status.
- Inspect the actual implementations of:
  reorder_point
  plan_orders
  project_stockout
  estimate_demand
  get_supplier_options
- Inspect the order lifecycle, delivery dates,
  budget calculations, and existing tests.
- Inspect the disruption scenario and its expected results.
- Save this complete prompt as:
  prompts/08_arrival_based_planning.md.

Problem:

The existing reorder_point and plan_orders calculations
can count all outstanding sent orders as immediately
available inventory, regardless of their arrival dates.

This can hide stockouts that occur before deliveries arrive.

Requirements:

1. Make reorder_point arrival-date aware.

   Do not treat future incoming orders as inventory
   available today.

   Evaluate projected inventory during the relevant
   replenishment lead-time horizon.

   Account for existing sent orders only from their
   actual expected arrival dates.

   Preserve the existing demand and safety-stock rules.

2. Make plan_orders arrival-date aware.

   Evaluate inventory and projected demand throughout
   the planning horizon, rather than relying only on
   total inventory position.

   Existing incoming orders must contribute to inventory
   only from their expected arrival dates.

3. Preserve the simulation date convention:
   - Today has not yet been sold.
   - Deliveries arrive before sales on their due date.
   - Sales consume inventory according to the existing
     projection rules.

4. Reuse project_stockout or introduce a shared
   date-aware projection helper where appropriate.

   Avoid duplicating inconsistent inventory logic.

5. Do not count draft or cancelled orders as
   confirmed incoming inventory.

   Do not count received orders twice.

6. Orders arriving after the planning deadline must
   not contribute to covering demand before the deadline.

7. Detect and report shortages that occur before
   an incoming order arrives.

   Do not claim that a later delivery covers demand
   that was already unmet.

8. Distinguish:
   - Shortages that can be prevented by a new order.
   - Shortages that cannot be prevented because even
     the earliest available supplier arrives too late.
   - Shortages caused by insufficient budget.

9. Preserve the existing budget, pack-size, EOQ,
   supplier minimums, shipping, discounts, supplier
   grouping, and lead-time override functionality.

10. Preserve the existing planning deadline of
    March 15, 2026.

11. If the simulated date has passed the deadline,
    handle that situation explicitly without crashing
    or silently changing the planning horizon.

12. Preserve the existing tool interfaces where possible.

    Update tool descriptions and the agent system
    message if necessary to communicate the new
    arrival-date-aware behavior.

13. Do not expose arbitrary SQL or simulation controls
    to the model.

14. Any required database changes must use a new
    migration. Never edit previous migrations.

Required acceptance tests:

A. Reorder point with late incoming inventory:

   Simulation date: March 1, 2026.
   PAPER on hand: 80 reams.
   Existing sent order: 200 reams.
   Existing order arrival: March 12.
   Replenishment lead time: 3 days.

   Verify that reorder_point reports PAPER below
   its reorder point.

   Verify that projected stock runs out on March 5
   under the required exercise fixture and projection
   convention.

   Do not incorrectly report 280 units as immediately
   available inventory.

B. Planning with late incoming inventory:

   Simulation date: March 1, 2026.
   PAPER on hand: 160 reams.
   Existing sent order: 200 reams.
   Existing order arrival: March 12.
   Available budget: $300.

   Verify that plan_orders warns that the proposed
   quantity covers less than the deadline needs.

   A later delivery must not hide earlier shortages.

C. Order arriving after the deadline:

   Repeat test B with the existing sent order arriving
   after March 15.

   Verify that the shortage warning remains.

D. Required regression without incoming orders:

   Run the original disruption scenario with North's
   reported lead-time delay and no outstanding orders.

   Verify the plan still proposes:
   - Product: PAPER.
   - Supplier: West Office Supply.
   - Quantity: 520 reams.
   - Total cost: $2,937.

   Do not hardcode these results.

   If the existing repository fixtures differ from the
   exercise specification, investigate and document
   the exact cause. Do not silently change historical
   data or weaken assertions to make a test pass.

E. Delivery timing boundary:

   Verify an order arriving on a projected sales day
   is available before that day's sales.

F. Order status handling:

   Verify drafts, received orders and other
   non-incoming orders are not incorrectly added
   to future inventory.

G. Early versus late delivery:

   Compare otherwise identical incoming orders
   with different arrival dates.

   Verify early arrivals can prevent shortages
   that late arrivals cannot prevent.

H. Unavoidable stockouts:

   Verify that shortages occurring before the earliest
   possible new delivery are explicitly reported.

I. Regression:

   Run all earlier tests.
   Preserve the Gradio UI, continuous sales, random
   messages, authorization rules, and supplier
   lead-time overrides.

After implementation:
- Run python -m pytest -q.
- Regenerate the existing Colab notebook.
- Validate notebook structure, syntax, source sync,
  and cleared outputs.
- Verify any new database migration using disposable
  PostgreSQL.
- Update README and the run log.
- Scan for exposed credentials.
- Report actual verification results and limitations.

Do not implement Task 5 yet.
Do not apply migrations to production without authorization.
Do not push changes to GitHub yet.

Return:
- Files created and modified.
- Explanation of the old and new calculations.
- Acceptance-test results with actual numeric outputs.
- Example of a shortage hidden by the previous logic.
- Verification of the required 520-unit West plan
  costing $2,937.
- Total pytest results.
- Notebook validation results.
- Any fixture differences or remaining issues.
