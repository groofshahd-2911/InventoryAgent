"""Exercise 2 controller tests with real LangGraph checkpoints and no hosted writes."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from inventory_agent.graph import build_inventory_graph
from inventory_agent.gradio_ui import InventoryUI, build_ui
from inventory_agent.service import InventoryService
from inventory_agent.tools import build_model_tools


class ScriptedModel:
    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        return AIMessage(content=f"Reply to {messages[-1].content}")


def session_for_test():
    run_id = str(uuid4())
    snapshot = {
        "state": {"run_id": run_id, "scenario": "disruption", "simulated_date": "2026-03-01",
                  "available_budget": "20000.00"},
        "offers": [{"supplier_id": 3, "supplier": "West Office Supply"}],
        "purchase_orders": [],
    }
    service = SimpleNamespace(_snapshot=lambda: deepcopy(snapshot),
                              list_inventory=lambda: {"state": dict(snapshot["state"])})
    graph = build_inventory_graph(ScriptedModel(), build_model_tools(InventoryService(None)), InMemorySaver())
    return SimpleNamespace(service=service, connection=object(), graph=graph), snapshot


def test_page_reload_restores_thread_and_checkpoint_history():
    session, _ = session_for_test()
    initial = InventoryUI(session).refresh(None)
    sent = InventoryUI(session).send(initial[0], "check paper", False)
    reloaded = InventoryUI(session).refresh(sent[0])
    assert reloaded[0] == initial[0]
    assert reloaded[1] == [
        {"role": "user", "content": "check paper"},
        {"role": "assistant", "content": "Reply to check paper"},
    ]


def test_scenario_reset_starts_new_thread_and_refreshes(monkeypatch):
    session, snapshot = session_for_test()
    ui = InventoryUI(session)
    original = ui.send(ui.refresh(None)[0], "before reset", False)
    next_run = str(uuid4())
    calls = []

    def reset(service, scenario):
        calls.append((service, scenario))
        snapshot["state"].update(run_id=next_run, scenario=scenario)
        return next_run

    monkeypatch.setattr("inventory_agent.gradio_ui.reset_scenario", reset)
    result = ui.reset(original[0], "anomaly")
    assert calls == [(session.service, "anomaly")]
    assert result[0].startswith(next_run + ":") and result[0] != original[0]
    assert result[1:6] == ([], "anomaly", "2026-03-01", "$20,000.00", [])
    assert ui.refresh(original[0])[1] == []


def test_advance_keeps_thread_and_refreshes_date(monkeypatch):
    session, snapshot = session_for_test()
    ui = InventoryUI(session)
    thread = ui.refresh(None)[0]

    def receive(connection, run_id, target):
        assert connection is session.connection
        assert run_id == snapshot["state"]["run_id"]
        assert target.isoformat() == "2026-03-02"
        snapshot["state"]["simulated_date"] = target.isoformat()
        return 1

    monkeypatch.setattr("inventory_agent.gradio_ui.receive_due", receive)
    result = ui.advance(thread)
    assert result[0] == thread and result[3] == "2026-03-02"
    assert "received: 1" in result[6]


def test_dashboard_refreshes_after_agent_and_filters_other_runs(monkeypatch):
    session, snapshot = session_for_test()
    ui = InventoryUI(session)
    thread = ui.refresh(None)[0]

    def turn(agent, thread_id, prompt, **kwargs):
        assert (agent, thread_id, prompt, kwargs["replenish"]) == (session, thread, "order", True)
        snapshot["state"]["available_budget"] = "19700"
        order = {"id": "current-order", "run_id": snapshot["state"]["run_id"], "supplier_id": 3,
                 "status": "sent", "lines": [{"sku": "PAPER", "units": 50, "expected_date": "2026-03-04"}],
                 "total": "300", "sent_on": "2026-03-01", "received_on": None}
        snapshot["purchase_orders"] = [order, dict(order, id="unrelated", run_id=str(uuid4()))]
        return True

    monkeypatch.setattr("inventory_agent.gradio_ui.run_turn", turn)
    result = ui.send(thread, "order", True)
    assert result[4:6] == ("$19,700.00", [[
        "current-order", "West Office Supply", "sent", "PAPER × 50", "$300.00",
        "2026-03-04", "2026-03-01", "", "", "",
    ]])


def test_operator_controls_are_ui_events_and_never_model_tools():
    session, _ = session_for_test()
    demo = build_ui(session)
    config = demo.get_config_file()
    assert sum(component["type"] == "browserstate" for component in config["components"]) == 1
    assert all(event["api_name"] is False for event in config["dependencies"])
    names = {tool.name for tool in build_model_tools(InventoryService(None))}
    assert len(names) == 14
    assert not ({"reset_scenario", "advance_clock", "advance_clock_with_receipts", "receive_due", "inventory_reset"} & names)
