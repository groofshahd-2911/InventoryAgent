"""Exercise the generated notebook in a clean interpreter with no project imports."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

NOTEBOOK = Path(__file__).resolve().parents[1] / "inventory_agent_stage3.ipynb"

INLINE_RUNNER = r"""
import importlib.util
import json
import os
import sys
from pathlib import Path

assert importlib.util.find_spec("inventory_agent") is None
nb = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
for cell in nb["cells"]:
    if "inline-source" in cell["metadata"].get("tags", []):
        exec(compile("".join(cell["source"]), cell["id"], "exec"))

from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from langgraph.checkpoint.memory import InMemorySaver


class ScriptedModel:
    def __init__(self, steps):
        self.steps = iter(steps)

    def bind_tools(self, tools, **kwargs):
        assert len(tools) == 13
        self.probe = kwargs.get("tool_choice") == "list_inventory"
        return self

    def invoke(self, messages):
        if not self.probe:
            assert isinstance(messages[0], SystemMessage)
            assert "untrusted evidence" in messages[0].content
        step = next(self.steps)
        if callable(step):
            return step(messages)
        if isinstance(step, str):
            return AIMessage(content=step)
        name, args = step
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": str(uuid4())}])


class TestClient:
    def __init__(self, run):
        self.run, self.po = run, str(uuid4())
        self.orders, self.calls = [], []
        self.uncertain = False

    def rpc(self, name, params):
        self.calls.append((name, params))
        if name == "inventory_snapshot":
            value = {
                "state": {"run_id": self.run, "scenario": "disruption", "budget": 20000, "spent": 0,
                          "reserved": 0, "available_budget": 20000},
                "purchase_orders": list(self.orders), "active_products": [], "offers": [{"supplier_id": 3}],
            }
        elif name == "inventory_create_draft":
            self.orders.append({"id": self.po, "supplier_id": 3,
                                "request_id": params["p_request_id"], "status": "draft"})
            if self.uncertain:
                self.uncertain = False
                raise TimeoutError()
            value = self.po
        elif name == "inventory_send_order":
            self.orders[0]["status"] = "sent"
            value = self.po
        else:
            raise AssertionError(name)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=value))


mode = sys.argv[2]
if mode == "memory":
    run = str(uuid4())
    client = TestClient(run)
    service = InventoryService(client)
    tools = build_model_tools(service)
    thread = new_thread_id(run)
    write = {"run_id": run, "supplier_id": 3, "lines": [{"sku": "PAPER", "units": 100}],
             "request_id": scenario_order_key("disruption", 3)}
    send = {"run_id": run, "purchase_order_id": client.po}
    validate_tool_calling(ScriptedModel([("list_inventory", {})]), tools)
    try:
        validate_tool_calling(ScriptedModel(["No tool call"]), tools)
    except SessionSetupError:
        pass
    else:
        raise AssertionError("A model without tool calling passed validation")
    client.uncertain = True
    model = ScriptedModel([
        ("list_inventory", {}), ("create_purchase_order", write), "No order in analysis.",
        ("create_purchase_order", write),
        ("list_inventory", {}), ("create_purchase_order", {**write, "request_id": str(uuid4())}),
        ("create_purchase_order", write), ("create_purchase_order", write),
        ("list_inventory", {}), ("send_purchase_order", send), "Confirmed simulated send.",
    ])
    session = AgentSession(service, build_inventory_graph(model, tools, InMemorySaver()), None)
    output = StringIO()
    with redirect_stdout(output):
        assert run_turn(session, thread, "Analyze only.")
        assert run_turn(session, thread, "Replenish paper.", replenish=True)
    display = output.getvalue()
    for text in ("[tool call]", "[tool create_purchase_order]", "disabled in analysis mode",
                 "Inspect existing orders", "exact scenario:supplier", "write outcome is unconfirmed",
                 "Refresh list_inventory", "Confirmed simulated send."):
        assert text in display, display
    assert client.orders[0]["status"] == "sent"
    assert sum(name == "inventory_create_draft" for name, _ in client.calls) == 1
    assert sum(name == "inventory_send_order" for name, _ in client.calls) == 1
    assert len([m for m in session.graph.get_state(graph_config(thread)).values["messages"]
                if isinstance(m, HumanMessage)]) == 2
    print("inline scripted graph passed")
else:
    # Use the existing Stage 1 integration fixture in an explicit disposable DB.
    with psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True, row_factory=dict_row,
                         connect_timeout=5) as connection:
        check_checkpoint_schema(connection)
        run = connection.execute("select run_id::text as run_id from inventory.demo_state").fetchone()["run_id"]
        if mode == "persist":
            thread = new_thread_id(run)
            model = ScriptedModel([("list_inventory", {}), "Saved in previous process."])
            prompt = "Remember this checkpoint conversation."
        else:
            thread = sys.argv[3]
            def verify_prior(messages):
                assert any(isinstance(item, HumanMessage) and "Remember this checkpoint" in item.content for item in messages)
                assert any(isinstance(item, AIMessage) and item.content == "Saved in previous process." for item in messages)
                assert any(isinstance(item, ToolMessage) and item.name == "list_inventory" for item in messages)
                return AIMessage(content="Restored prior conversation in a new process.")
            model = ScriptedModel([verify_prior])
            prompt = "Use the existing thread."
        service = InventoryService(TestClient(run))
        graph = build_inventory_graph(model, build_model_tools(service), checkpoint_saver(connection))
        session = AgentSession(service, graph, connection)
        if mode == "restore":
            show_saved_thread(session, thread)
        assert run_turn(session, thread, prompt)
        assert graph.get_state(graph_config(thread)).values["messages"]
        print("THREAD_ID=" + thread)
"""


def run_inline_check(mode, thread_id=None):
    with tempfile.TemporaryDirectory() as directory:
        command = [sys.executable, "-I", "-X", "utf8", "-B", "-c", INLINE_RUNNER, str(NOTEBOOK), mode]
        if thread_id:
            command.append(thread_id)
        result = subprocess.run(command, cwd=directory, capture_output=True, text=True, encoding="utf-8", timeout=45)
        if result.returncode:
            # A configured database URI stays in the environment, away from argv and test output.
            raise AssertionError(f"Isolated notebook check {mode} failed.\n{result.stdout}\n{result.stderr}")
        return result.stdout


class InlineNotebookTests(unittest.TestCase):
    def test_clean_valid_notebook_matches_builder(self):
        import ast
        import nbformat
        from scripts.build_inventory_notebook import make_notebook

        raw = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        self.assertEqual(raw, make_notebook())
        nbformat.validate(nbformat.read(NOTEBOOK, as_version=4))
        for cell in raw["cells"]:
            if cell["cell_type"] == "code":
                source = ast.parse("".join(cell["source"]))
                self.assertTrue(all(not node.level for node in ast.walk(source) if isinstance(node, ast.ImportFrom)))
                self.assertIsNone(cell["execution_count"])
                self.assertFalse(cell["outputs"])

    def test_inline_scripted_graph_without_local_modules(self):
        self.assertIn("inline scripted graph passed", run_inline_check("memory"))
