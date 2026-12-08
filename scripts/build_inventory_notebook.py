"""Generate the standalone Stage 3 Colab notebook from checked-in Python sources."""

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "inventory_agent_stage3.ipynb"
MODULES = (
    ("Deterministic inventory calculations", "calculations"),
    ("Supabase inventory service", "service"),
    ("Urgency-first order planning", "planning"),
    ("The 14 model-facing tool schemas", "tools"),
    ("Private notebook operator utilities", "notebook"),
    ("Agent graph, model validation and PostgreSQL persistence", "graph"),
    ("Scenario prompts and outcome checks", "scenarios"),
)


def inline_source(module):
    source = (ROOT / "inventory_agent" / f"{module}.py").read_text(encoding="utf-8")
    rows = source.splitlines(keepends=True)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.level:
            for index in range(node.lineno - 1, node.end_lineno):
                rows[index] = "\n"
    result = "".join(rows)
    ast.parse(result)
    return result


def make_notebook():
    cells = []

    def add(kind, text, *, inline=False):
        cell = {"cell_type": kind, "id": f"inventory-{len(cells):02d}", "metadata": {},
                "source": text.strip("\n").splitlines(keepends=True)}
        if kind == "code":
            ast.parse("".join(cell["source"]))
            cell.update(execution_count=None, outputs=[])
            if inline:
                cell["metadata"]["tags"] = ["inline-source"]
        cells.append(cell)

    def section(title, code, note=None):
        add("markdown", f"## {title}" + (f"\n\n{note}" if note else ""))
        add("code", code)

    add("markdown", """# Inventory agent · Stage 3

Run the setup and application cells in order. Add these five values to Colab Secrets and enable notebook access for each.

- `OPENAI_API_KEY` and `OPENAI_MODEL` for a model your account can call with tools.
- `SUPABASE_URL` and `SUPABASE_KEY` for InventoryAgent project `qgkhocrfacsfrhfbybsf`. Use the trusted server-side key only in a private notebook.
- `SUPABASE_DB_URI` for the same project's **session pooler** on port **5432**, with `sslmode=require` or stronger. Use a trusted database role with checkpoint write and exercise access.

The session-opening cell runs one small model capability probe. The explicit operator cells start with inactive settings. Running every cell as shipped opens and closes a session without resetting a scenario, advancing its clock, or placing an order.

Tool results include untrusted supplier text. Keep notebook outputs private if they contain exercise data you do not want to share. Save the printed thread ID before closing the runtime. A reset replaces the run and its threads.""")
    dependencies = []
    for stage in (1, 2, 3):
        requirements = (ROOT / f"requirements-stage{stage}.txt").read_text(encoding="utf-8")
        dependencies.extend(line for line in requirements.splitlines() if line.strip() and not line.startswith("#"))
    section("Install pinned packages", "import subprocess\nimport sys\n\n"
            f"PINS = {json.dumps(dependencies, indent=4)}\n"
            "subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', *PINS], check=True)\n")
    for title, module in MODULES:
        add("markdown", f"## {title}")
        add("code", inline_source(module), inline=True)

    section("Open the graph session and validate the model", """
session = open_inventory_session(load_colab_secrets())
thread_id = None
print("Model tool calling and the pre-applied checkpoint schema are ready.")
""")
    section("Reset a scenario and create a fresh thread", """
SCENARIO_TO_RESET = None  # Choose disruption, anomaly, consolidation, budget or injection.

if SCENARIO_TO_RESET is not None:
    try:
        reset_run = reset_scenario(session.service, SCENARIO_TO_RESET)
    except ScenarioResetRejected as error:
        print(error)
    except Exception as error:
        print(f"Reset outcome unconfirmed ({type(error).__name__}). Inspect the current run before retrying.")
    else:
        thread_id = new_thread_id(reset_run)
        print("Save this thread ID:", thread_id)
""", "Run this operator cell only to reset the exercise. For a restart or follow-up, use the restore cell below and skip reset.")
    section("Restore a saved thread after a restart", """
THREAD_TO_RESTORE = None  # Paste the previously printed thread ID, as a Python string.

if THREAD_TO_RESTORE:
    show_saved_thread(session, THREAD_TO_RESTORE)
    thread_id = THREAD_TO_RESTORE
""", "After a runtime restart, rerun the setup, application and session-opening cells. Set the saved ID here. The graph retrieves its conversation from PostgreSQL.")
    section("Run the selected scenario prompt", """
SCENARIO_TO_RUN = None  # Select the scenario matching the current run.

if SCENARIO_TO_RUN is not None:
    if not thread_id or session.service.list_inventory()["state"]["scenario"] != SCENARIO_TO_RUN:
        raise ValueError("Create or restore a thread for this scenario first")
    replenish, scenario_prompt = SCENARIO_EXERCISES[SCENARIO_TO_RUN]
    run_turn(session, thread_id, scenario_prompt, replenish=replenish)
""", "Replenishment prompts authorize simulated orders in the current run. Tool calls and their results appear in execution order.")
    section("Check scenario outcomes", """
RUN_OUTCOME_CHECKS = False

if RUN_OUTCOME_CHECKS:
    if not thread_id:
        raise ValueError("Create or restore a thread first")
    print(json.dumps(check_scenario_outcome(session, thread_id), indent=2))
""")
    section("Follow up on the same thread", """
FOLLOW_UP = ""  # Example: Explain the supplier evidence you relied on.
FOLLOW_UP_REPLENISH = False  # Enable only when the follow-up requests simulated ordering.
FOLLOW_UP_CANCEL_ORDER_ID = None  # Set the exact order UUID only to authorize its cancellation.

if FOLLOW_UP.strip():
    if not thread_id:
        raise ValueError("Create or restore a thread first")
    run_turn(session, thread_id, FOLLOW_UP, replenish=FOLLOW_UP_REPLENISH,
             cancel_order_id=FOLLOW_UP_CANCEL_ORDER_ID)
""", "Use a separate follow-up to authorize a specific cancellation. Keep replenishment disabled on that turn.")
    section("Configure the supplier message seed", """
SUPPLIER_MESSAGE_SEED = None  # Set an integer before the first clock advance, or keep the existing seed.

if SUPPLIER_MESSAGE_SEED is not None:
    current_run = session.service.list_inventory()["state"]["run_id"]
    set_supplier_message_seed(session.connection, current_run, SUPPLIER_MESSAGE_SEED)
    print("Supplier message seed:", SUPPLIER_MESSAGE_SEED)
""", "With the Task 3 migration installed, the seed persists across scenario resets. Use the same scenario and seed to replay the same notices.")
    section("Advance the clock and receive orders", """
RUN_RECEIPT = False
TARGET_DATE = None  # ISO date to advance, or None to receive through the existing clock.

if RUN_RECEIPT:
    current_run = session.service.list_inventory()["state"]["run_id"]
    try:
        received = receive_due(session.connection, current_run, TARGET_DATE)
    except Exception as error:
        print(f"Receipt outcome unconfirmed ({type(error).__name__}). Check the current clock and order statuses.")
    else:
        print("Orders received:", received)
""", "With the Task 2 migration installed, advancing sells through the day before the target and receives orders due through the target. The target date remains unsold. A blank target receives orders due today without generating sales.")
    section("Close the checkpoint connection", """
close_inventory_session(session)
""", "Run when finished. To continue after reopening the runtime, keep the thread ID and skip scenario reset.")
    return {
        "cells": cells,
        "metadata": {
            "colab": {"provenance": []},
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
        },
        "nbformat": 4, "nbformat_minor": 5,
    }


if __name__ == "__main__":
    NOTEBOOK.write_text(json.dumps(make_notebook(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
