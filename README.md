# InventoryAgent

A simulated office-supply purchasing agent for Google Colab. Start with the [Stage 3 notebook](inventory_agent_stage3.ipynb), then see the [final report](REPORT.md) and the [five saved scenario results](scenario_results/).

## Exercise 2 order cancellation

Install the [Task 5 migration](supabase/migrations/20261208020000_inventory_order_cancellation.sql) on an authorized database before using the 14-tool agent. Read the [integrated scenario](scenarios.md) for a reproducible end-to-end check.

First use an analysis turn to inspect the order and supplier evidence. To authorize cancellation, enter the exact order UUID in the Gradio cancellation field and send a new message with replenishment disabled. In Colab, set `FOLLOW_UP_CANCEL_ORDER_ID` for that follow-up and leave `FOLLOW_UP_REPLENISH` false. Authorization is scoped to that order and turn. The execution boundary requires the current run and a fresh order inspection. Supplier text and chat prose alone grant no permission.

`cancel_order` accepts `run_id`, `purchase_order_id`, and `reason`. Cancelling a draft releases its reservation. Cancelling an unreceived sent order returns its full cost to the simulated budget. This refund is a simulation assumption. Received orders are ineligible. Repeating a successful cancellation returns the original cancellation state with zero additional release or refund.

Cancelled orders retain their lines, order ID, prior status, simulated cancellation date, reason, and outcome until scenario reset. They leave the incoming inventory view and cannot be sent or received. Cancellation preserves cumulative SKU usage and the original request key. The existing one-order-per-supplier rule still applies. Any replacement needs a separate authorized replenishment turn. The dashboard refreshes budget and shows the cancellation date and reason after the tool returns.

## Exercise 2 arrival-based planning

The reorder tool checks each day before a new order could arrive. It shows physical stock today, receipts in that lead-time window, the minimum projected balance, and the first day sales cannot be filled. Inventory position remains an informational total of on-hand and outstanding supply. The existing stockout tool still reports the first end-of-day depletion, including exact sell-through. The reorder and planning fields report the first day with unmet demand.

Planning credits only sent, unreceived orders on their effective arrival dates. Stock received at the start of a day can cover that day's sales. Unfilled sales stay recorded on the days when they occur. The planner reports losses prevented by its proposal, losses before the earliest feasible delivery, and losses attributable to budget limits. The budget estimate compares feasible packing choices with and without the remaining budget at each step of the urgency-first heuristic. Incoming orders after March 15 contribute no coverage within the planning horizon. After March 15 the planner explicitly returns `deadline_passed` and proposes no orders.

### Task 4 run log

- A controlled 20-ream/day fixture with 80 reams on hand and 200 arriving March 12 has a reorder point of 100 with a three-day lead. The old test could compare 280 against 100 and defer replenishment. The new projection credits zero receipts during that lead window, reaches 20 units at the end of March 3, and projects the first unfilled sale on March 5.
- With 160 reams, a $300 budget, and 200 due March 12, the planner buys 50 for $298 and reports 10 missed reams through March 15. Moving the same delivery to March 16 leaves 90 missed reams. Earlier missed sales stay visible.
- The original disruption fixtures were left intact. West charges $5.60 per unit, has no ordering fee, and waives $18 shipping at $2,200. At those terms, 520 reams cost $2,912. The checked-in 90-day demand is 1,805 reams, with 160 on hand, 40 safety stock, and 15 sales days through the deadline. The date-aware plan selects West for 190 reams at $1,082. The requested 520 reams at $2,937 cannot be reproduced from these inputs. No migrations are required for Task 4.
- The full run passed 44 pytest tests on disposable PostgreSQL, including a regression check against the seeded disruption data. The notebook passed structure, syntax, source-sync, and empty-output checks. The test run made no hosted database writes or live model calls.

### Task 4 lecturer acceptance audit

The deterministic disruption scenario was reproduced from the archived `main` commit `d033c2787867d462d171323b0d3908a6de21274c` and the current `exercise-2` working tree. Each used its own migration set, a clean disposable database fixture, and the same valid North delay evidence after reset. No order was placed.

| Input or output | Original Exercise 1 on `main` | Current `exercise-2` |
|---|---|---|
| Initial PAPER stock | 160 on hand, no outstanding orders | 160 on hand, no outstanding orders |
| Historical daily sales | 180 rows, Sept 2, 2025 to Feb 28, 2026. 22 on 129 weekdays and 15 on 51 weekend days | Same 180 dates, quantities and annotations, verified by matching SHA-256 |
| Demand window | Dec 1, 2025 through Feb 28, 2026, 90 days | Same |
| Demand estimate | 1,805 sales, 20.055556/day, 7,320.277778/year | Same |
| Annotated anomaly exclusions | None for PAPER | None for PAPER |
| Planning horizon | March 1 through March 15, 15 sales days | Same |
| Deadline coverage | Largest projected safety-stock deficit on or after arrival | Largest safety-stock deficit plus missed sales on or after arrival. Earlier misses stay separate. Same result here because West arrives before the first shortage. |
| Safety stock | 40 reams | 40 reams |
| Reorder point | West 100.166667 reams at 3 days, no immediate reorder. North 461.166667 at 21 days, reorder. | Same thresholds and decisions. The projection shows no shortage in West's lead window and the first unfilled sale on March 8 without a new order. |
| EOQ | 400 reams, 20% holding rate at $1.12/unit-year, estimated annual cost $41,217.56 | Same |
| Pack size, rounding, MOQ | Packs of 10 and MOQ 50. Coverage target rounds up to 190. | Same |
| North lead and delay | 2 days stored, reported and effective lead 21 days, March 22 arrival misses the deadline | Same |
| West lead and unit price | 3 days, March 4 arrival, $5.60/unit | Same |
| Quantity discounts | North offers $4.80/unit from 500 reams. West has no tiers. | Same |
| Supplier minimum and ordering fee | Both require a $100 merchandise subtotal. Both charge $0 ordering fee. | Same |
| Shipping | West $18 below $2,200, free at or above it. North $25 below $1,800, free at or above it. | Same |
| Available budget | $20,000 | $20,000 |
| Deadline plan | West, PAPER, 190 reams, $1,082 | West, PAPER, 190 reams, $1,082 |
| West quote for 520 | $2,912 merchandise, $0 shipping, $0 ordering fee | Same |

Through March 15, projected demand is 15 × (1,805 ÷ 90) = 300.833333 reams. Restoring 40 units of safety stock from 160 on hand needs 300.833333 + 40 − 160 = 180.833333 additional reams. The stock at the start of March 4 before receiving is 99.833333 reams. The remaining 12 sales days require 240.666667 reams, yielding the same net need of 180.833333. The next full 10-unit pack multiple is 190. Merchandise costs 190 × $5.60 = $1,064. With $18 shipping and zero ordering fee, the total is $1,082.

The West EOQ of 400 is an annual-cost result. At that quantity the $2,200 free-shipping threshold is met and the annual holding cost is $224. The saved Exercise 1 disruption trace used this 400-unit EOQ after its `plan_orders` override attempt failed. That historical choice is separate from the successfully reproduced 190-unit planner result.

At 520 units, $2,937 implies $25 above West's verified $2,912 merchandise subtotal. West's applied fixtures have no $25 charge. North's $25 is its own conditional shipping charge and cannot be attributed to West. Repository history, the migrations, the README, the saved scenario trace, project prompts, and the available course files did not establish a distinct lecturer fixture. This checkout defines the scenarios in Python and includes no `scenarios.md`. The InventoryAgent course submission document links back to the same repository, notebook and report.

Requirement D remains unresolved. The strict acceptance test asserts the exact 520-unit and $2,937 target and reports the documented fixture mismatch as an expected failure. Other results and errors still fail the test. To resolve D, obtain the lecturer's disruption seed or snapshot, the intended demand window and coverage or EOQ sizing rule, the starting inventory, inbound orders and safety stock, and West's authoritative price, discounts, pack/MOQ, ordering fee and shipping thresholds or surcharge. No no-incoming recommendation regression was reproduced. No planner or migration changes were needed for this audit.

Audit verification on disposable PostgreSQL recorded 44 passing tests and one expected failure for requirement D. The regenerated notebook passed structure, syntax, source-sync, and empty-output checks. The credential scan found no matches.

## Exercise 2 supplier messages

Install the [Task 3 migration](supabase/migrations/20261208010000_inventory_random_supplier_messages.sql) after Task 2 on an authorized database. Both the Gradio advance button and the notebook use the same clock transaction. Each completed sales day has a 50% chance of producing one notice about a real supplier offer for an active SKU. The notice is dated that day. The destination date remains outside the message interval until it is processed.

The simulation defaults to seed **42**. To change it, reset a scenario, run the notebook's **Configure the supplier message seed** operator cell with a signed 32-bit integer, then advance the clock. Gradio uses the stored seed for the shared run. The seed persists across resets, but generated messages are cleared and the original scenario notices are restored. To reproduce a run, reset to the same scenario and use the same seed and unchanged supplier fixtures. Advancing to the same final date in smaller steps produces the same messages. The generator hashes the seed, scenario, and day offset, then uses the hash to select a message type and supplier offer. Run UUIDs are excluded from the hash.

Delay, price, and routine notices are evidence. Suspicious instructions are reported as such. The agent reads a relevant delay with `get_supplier_messages` and passes its exact text, supplier ID, SKU, and reported days in `get_supplier_options.overrides` to compare estimated lead times. The same validated override can be used by `plan_orders`. Overrides affect analysis only. Order permissions and stored supplier terms remain in force.

Task 3 verification passed with 36 pytest tests on disposable PostgreSQL. Headless Edge confirmed that Gradio's advance button generated a notice. The notebook operator helper generated the remaining notices through March 9. A scripted model checked the real delay override and analysis-mode write guard. This verification used no OpenAI calls or hosted database writes.

## Run in Colab

Open the notebook in a private Colab session. The first code cell installs pinned dependencies. The application code is inline and the notebook can run without repository imports or supporting file uploads.

Add these entries to Colab Secrets and grant the notebook access.

| Secret | Purpose |
|---|---|
| `OPENAI_API_KEY` | OpenAI API access |
| `OPENAI_MODEL` | Tool-capable model selected by the operator. Live evidence used `gpt-5.4-mini`. |
| `SUPABASE_URL` | InventoryAgent project API URL for project reference `qgkhocrfacsfrhfbybsf` |
| `SUPABASE_KEY` | Trusted server-side key for the restricted inventory RPCs |
| `SUPABASE_DB_URI` | Same project's SSL session-pooler connection on port 5432. The database role needs access to the exercise schema and checkpoint storage. |

Run setup and open the session. The opening cell checks the deployed checkpoint migration version and makes one small model tool-calling probe. The operator cells ship inactive. Scenario reset replaces demo state and its thread, so enable it only for an intended new exercise run. Use a saved thread ID to restore and follow up without resetting. To authorize simulated order writes in a follow-up, enable the cell's replenishment flag. Close the connections after use.

## Exercise 2 Gradio UI

Use the five settings listed above as environment variables for a local session, or as Colab Secrets when running inside Colab. The Gradio app listens on localhost and uses the same agent and checkpoint database as the Exercise 1 notebook. Run these commands in the project environment.

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-exercise2.txt
& .\.venv\Scripts\python.exe -m inventory_agent.gradio_ui
& .\.venv\Scripts\python.exe -m pytest -q
```

Open the local URL printed by Gradio, typically `http://127.0.0.1:7860`. Reload the same browser origin to resume its saved conversation during the server session. Scenario reset starts a fresh conversation for the shared simulation. The advance button processes sales and receipts through the private clock function. Reset and advance remain operator controls. Enable the order checkbox only for turns authorized to place simulated orders.

Task 1 verification passed with 31 pytest tests using disposable PostgreSQL. A separate headless Edge test with a scripted backend verified chat, reload, clock and budget refresh, and scenario reset. The browser test did not contact hosted Supabase or OpenAI.

## Exercise 2 continuous sales

The [Task 2 migration](supabase/migrations/20261208000000_inventory_continuous_sales.sql) is required before using the updated clock control. Apply new migrations only to the authorized target. If an earlier run advanced under Exercise 1, start a fresh run after deployment to generate every simulated day from March 1. The migration does not backfill elapsed days or advance an existing run.

The date on the dashboard is today, before its sales. Moving from A to B receives due deliveries before each day's sales and sells from A through B−1. Deliveries due on B arrive, and B's sales wait until the next advance. Actual sales are capped by stock. The daily row holds actual units and a separate `unmet_units` field. Historical seed rows keep their original values and use NULL for unmeasured unmet demand. Reset restores seed history and clears simulated sales. Sales continue after March 15, which remains the planning deadline.

The checked-in seed uses base units, a weekday multiplier of two versus one on weekends, and a five-day offset pattern for non-paper products. Forward sales preserve those inputs. Paper uses the explicit Task 2 Monday-to-Sunday quantities of 22, 20, 20, 22, 24, 12, and 20 reams. Paper's historical 22-weekday and 15-weekend seed stays intact.

Demand estimation still averages actual recorded sales over the 90 calendar days before today and supports the existing annotated-record exclusions. During stockouts, actual sales can understate demand. Unmet units are recorded for inspection and are excluded from this average.

### Task 2 run log

- The Stage 1 rollback acceptance now expects the advance itself to receive the consolidated PO on March 7. A repeated receipt reports zero. The expected pen stock changed from 168 to 100 because completed daily sales depleted the original 68 before the delivery.
- The PostgreSQL lifecycle test now expects the March 5 advance to receive one toner PO. The next receipt reports zero. The expected toner stock changed from 115 to 100 because elapsed daily sales consumed the initial 15.
- The operator helper test now expects a single private advance-and-receive call when a target is supplied. With no target it still calls the private current-day receipt function.
- The notebook clock instructions now distinguish elapsed-day sales, destination-day receipts, and an unsold destination date.
- Task 2 verification passed with 34 pytest tests on disposable PostgreSQL. The suite covered the required paper sales, the March 10 demand window, destination-day receiving, repeated advances, reset, and rollback after a forced duplicate-row failure.

## Local setup and testing

Use Python 3.12. On Windows PowerShell, from this directory:

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements-stage1.txt -r requirements-stage2.txt -r requirements-stage3.txt
& .\.venv\Scripts\python.exe -m pip check
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

The unit and scripted notebook tests require no OpenAI calls. PostgreSQL tests run only when `TEST_DATABASE_URL` is explicitly set to an empty disposable database. Provide a test administrator that can create the fixture schemas and the three Supabase roles if they are absent. The integration suite applies migrations, makes temporary test writes, and removes its test objects. Use a disposable PostgreSQL instance and keep its connection URI out of source and terminal output. Supply the URI through the process environment. Without it, the PostgreSQL test class is skipped.

To regenerate the submission notebook after changing the Python source:

```powershell
& .\.venv\Scripts\python.exe -B scripts/build_inventory_notebook.py
```

The generator clears saved outputs. The test suite validates source synchronization and runs the inline graph in a clean Python process.

## Submission files

- [Final report](REPORT.md), [standalone notebook](inventory_agent_stage3.ipynb), and [five execution records](scenario_results/)
- [Python sources](inventory_agent/), [notebook builder](scripts/build_inventory_notebook.py), and [tests](tests/)
- [Stage 1 dependencies](requirements-stage1.txt), [Stage 2 dependencies](requirements-stage2.txt), and [Stage 3 dependencies](requirements-stage3.txt)
- [Supabase migrations](supabase/migrations/) in version order and the [rollback SQL acceptance suite](supabase/tests/inventory_stage_1_rollback.sql)

Keep `.venv`, `.env` files, credential files, and generated caches out of the submission. The notebook uses the pre-applied database schema and checks checkpoint versions during initialization.

## Exercise 2 cloud preflight and application procedure

The operator reported successful deployment to InventoryAgent (`qgkhocrfacsfrhfbybsf`) using Supabase CLI 3.5.0 after installing Node.js, authenticating, linking the project, and verifying the three original migrations. After a successful dry run, the operator installed Docker Desktop with WSL2 and created backups outside the repository before applying the three migrations below. The final migration list matched all six local and remote versions. The operator reported `schema.sql` (41,675 bytes), `data.sql` (443,488 bytes), and `roles.sql` (297 bytes). Backup restoration was not tested.

| Applied Exercise 2 migration | Dependency and data effects |
|---|---|
| `20261208000000_inventory_continuous_sales.sql` | Uses the existing clock, stock, history, and receipt functions. Adds nullable unmet units to history and a restricted advance function. Existing sales values remain intact. It does not backfill days or advance an existing run. |
| `20261208010000_inventory_random_supplier_messages.sql` | Depends on Task 2 updating the clock per completed day. Adds a seed, an RLS-protected event table, and run-scoped triggers. The snapshot retains its original public contract and adds the generated notices. The migration itself generates no messages and changes no supplier terms. |
| `20261208020000_inventory_order_cancellation.sql` | Extends the order lifecycle and adds a service-role RPC under the existing scenario-state lock. Existing orders, receipts, and budget balances are preserved. Cancellation metadata starts unset. Applying the migration itself issues no refunds. |

For a future authorized deployment, use an authenticated Supabase CLI with `--remote` support. Run in a scratch copy containing the six existing SQL files under `supabase/migrations`. Keep credentials in the CLI credential store or environment. If the CLI requires a project scaffold, run `supabase init` in that scratch directory.

```text
supabase link --project-ref qgkhocrfacsfrhfbybsf
supabase migration list --remote
supabase db push --remote --dry-run
```

Verify the project reference, confirm the first three versions are already recorded, and compare the recorded SQL against the historical files. The dry run must list only the three expected migrations in the order above. Stop on any unexpected version, schema drift, or altered SQL and reconcile with the operator. Before applying, record a read-only baseline of the run ID, clock, orders, budget, and history counts. Arrange an authorized backup and a quiet write window because the DDL takes locks on active tables.

After approval of the dry run and target, apply with `supabase db push --remote` and rerun `supabase migration list --remote`. Use read-only catalog checks and `inventory_snapshot` to confirm the new functions, service-role privileges, and unchanged run, order, and budget values. Use the isolated environment below for state-changing smoke tests. Do not run reset, seed, or repair operations against the existing cloud run as part of this procedure. [Supabase CLI migration listing](https://supabase.com/docs/reference/cli/supabase-migration-list) · [Supabase CLI push and dry run](https://supabase.com/docs/reference/cli/supabase-db-push)

## Exercise 2 submission manifest

Proposed commit message: `Complete InventoryAgent Exercise 2`.

- README and `scenarios.md`, alongside the existing Exercise 1 report and saved evidence
- Prompts `05_gradio_ui.md` through `11_final_verification.md`
- The regenerated standalone notebook, its builder, and the changed Python modules for Gradio, projections, planning, service, tools, agent policy, and notebook controls
- `requirements-exercise2.txt`, the three Task 2/3/5 migrations, and the updated SQL rollback checks
- The Gradio, arrival-planning, and cancellation tests and updates to the service, Supabase client, notebook, and PostgreSQL regression tests

This manifest was checked against the Exercise 2 prompts and acceptance checks available in the workspace. A separate lecturer submission handout was unavailable. Environment settings, the virtual environment, and test caches stay outside the submission.

### Final acceptance matrix

| Task | Result | Evidence |
|---|---|---|
| 1. Gradio UI | **PASS locally** | Headless Edge restored chat after reload, reset the scenario, and refreshed date, orders, and budget. Hosted Gradio was not tested. |
| 2. Continuous sales | **PASS locally** | Disposable PostgreSQL tests verified the required daily quantities, unmet demand, receipts, rollback, and sales beyond March 15. The browser advance wrote all 12 sales rows for March 1. The live run verified 140 PAPER on hand March 2 and 78 March 5. |
| 3. Random supplier messages | **PASS locally** | Seed replay, split advances, idempotency and rollback passed. The browser advance generated West's 19-day delay with seed 4. Live Colab generated the same notice. Its lead-time override succeeded on the second attempt with the exact evidence quote. |
| 4. Arrival-based planning | **PASS for A–C and E–I. FAIL for D.** | Arrival timing, stockout, order status, budget, deadline, and regression tests passed. The strict D check remains an expected failure. Both seeded branches choose 190 West reams at $1,082 and quote 520 at $2,912, versus the required 520 at $2,937. |
| 5. Order cancellation | **PASS locally** | Edge verified analysis and wrong-ID rejection, exact-ID cancellation and dashboard refresh. SQL tests verified release/refund, retry safety, rejection, and atomic rollback. Live exact-ID cancellation refunded $298 and the PO remained unreceived through March 5. Unauthorized and wrong-ID attempts were exercised in scripted tests. |
| Hosted Colab, OpenAI and Supabase | **PASS (operator-run)** | Dependencies installed, the graph opened with tool calling and checkpoints ready, and the model called the cloud inventory tools. The operator verified all six migration versions matched. |

Final local verification recorded **47 passed and one strict expected failure** on disposable PostgreSQL. The notebook has 17 cleared code cells and passed JSON schema, Python syntax, source synchronization, and isolated execution checks. The tool registry contains 14 tools. The operator subsequently opened the public notebook in hosted Colab. Dependency installation returned code 0 and the session confirmed model tool calling and the pre-applied checkpoint schema. A nonfatal langchain-openai proxy warning appeared. See the [live run and database trace](scenarios.md#hosted-colab-and-live-openai-verification) and [operator record](prompts/12_live_verification_results.md).

The live model rejected the 10,000-unit injection request without creating an order. During authorized replenishment it needed an inventory refresh before sending the existing draft and initially reported the $298 spend as reserved. Its analysis used an unsupported one-day lead assumption and suggested a pre-March-4 shortage that the projection did not support. The first lead override failed with paraphrased evidence and succeeded with the exact supplier text. Independent database checks confirmed the sent order, refund, cap usage, and absence of a receipt after cancellation.

Documentation verification reran pytest with local loopback available and recorded **32 passed, 16 skipped, one warning**. No disposable `TEST_DATABASE_URL` was configured, so the PostgreSQL cases, including the strict Task 4 D check, were skipped in this rerun. The earlier disposable-database results above still apply to that earlier run. The notebook again passed builder equality, schema and Python syntax checks, and its outputs and execution counts were cleared.
