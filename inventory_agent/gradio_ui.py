"""Gradio operator UI for the existing inventory simulation."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import gradio as gr
from langchain_core.messages import AIMessage, HumanMessage

from .graph import SECRET_NAMES, close_inventory_session, new_thread_id, open_agent, run_turn, turn_config
from .notebook import SCENARIOS, ScenarioResetRejected, receive_due, reset_scenario
from .service import _setting


def _matches_run(thread, run_id):
    try:
        prefix, suffix = thread.split(":", 1)
        return prefix == run_id and str(UUID(suffix)) == suffix
    except (AttributeError, ValueError):
        return False


def _money(value):
    return "$" + format(Decimal(str(value)), ",.2f")


def _chat(messages):
    chat = []
    for message in messages:
        if not isinstance(message, (HumanMessage, AIMessage)):
            continue
        body = message.content
        if isinstance(body, list):
            body = "\n".join(block if isinstance(block, str) else block.get("text", "")
                             for block in body if isinstance(block, str) or
                             (isinstance(block, dict) and block.get("type") == "text"))
        if body:
            chat.append({"role": "user" if isinstance(message, HumanMessage) else "assistant", "content": body})
    return chat


class InventoryUI:
    def __init__(self, session):
        self.session = session

    def view(self, thread=None, notice="", *, snapshot=None):
        if snapshot is None:
            snapshot = self.session.service._snapshot()
        state = snapshot["state"]
        run_id = state["run_id"]
        if not _matches_run(thread, run_id):
            if thread and not notice:
                notice = "The simulation run changed. A new conversation is ready."
            thread = new_thread_id(run_id)
        saved = self.session.graph.get_state(turn_config(thread))
        suppliers = {offer["supplier_id"]: offer["supplier"] for offer in snapshot["offers"]}
        orders = []
        for order in snapshot["purchase_orders"]:
            if order["run_id"] != run_id:
                continue
            lines = order["lines"] or []
            orders.append([
                order["id"], suppliers.get(order["supplier_id"], str(order["supplier_id"])), order["status"],
                ", ".join(f'{line["sku"]} × {line["units"]}' for line in lines),
                _money(order["total"]), max((line["expected_date"] for line in lines), default=""),
                order["sent_on"] or "", order["received_on"] or "",
                order.get("cancelled_on") or "", order.get("cancellation_reason") or "",
            ])
        return (thread, _chat(saved.values.get("messages", [])), state["scenario"],
                state["simulated_date"], _money(state["available_budget"]), orders, notice)

    def refresh(self, thread, notice=""):
        try:
            return self.view(thread, notice)
        except Exception:
            message = "Could not refresh the simulation. Retry Refresh to check current state."
            return (*([gr.skip()] * 6), f"{notice} {message}".strip())

    def send(self, thread, prompt, replenish, cancel_order_id=None):
        if not prompt or not prompt.strip():
            return (*self.refresh(thread, "Enter a message first."), gr.skip())
        if cancel_order_id and replenish:
            return (*self.refresh(thread, "Use separate turns for cancellation and replenishment."), gr.skip())
        if cancel_order_id:
            try:
                cancel_order_id = str(UUID(cancel_order_id.strip()))
            except ValueError:
                return (*self.refresh(thread, "Enter a valid order ID to authorize cancellation."), gr.skip())
        try:
            snapshot = self.session.service._snapshot()
            if thread and not _matches_run(thread, snapshot["state"]["run_id"]):
                return (*self.view(thread, "The run changed. Review it before sending.", snapshot=snapshot), gr.skip())
            thread = thread or new_thread_id(snapshot["state"]["run_id"])
            done = run_turn(self.session, thread, prompt.strip(), replenish=replenish, cancel_order_id=cancel_order_id,
                            on_message=lambda message: None, report=lambda message: None)
            notice = "" if done else "The turn stopped. Check the conversation and orders before retrying."
        except Exception:
            notice = "The turn could not finish. Check the conversation and orders before retrying."
        return (*self.refresh(thread, notice), "" if not notice else gr.skip())

    def reset(self, thread, scenario):
        if scenario not in SCENARIOS:
            return self.refresh(thread, "Select a scenario first.")
        try:
            run_id = reset_scenario(self.session.service, scenario)
            thread = new_thread_id(run_id)
            notice = "Scenario reset. A new conversation is ready."
        except ScenarioResetRejected:
            notice = "The database rejected the reset. Check that the reset correction is deployed."
        except Exception:
            notice = "Reset outcome unconfirmed. Check the current run before retrying."
        return self.refresh(thread, notice)

    def advance(self, thread):
        try:
            snapshot = self.session.service._snapshot()
            state = snapshot["state"]
            if not _matches_run(thread, state["run_id"]):
                return self.view(thread, "The run changed. Review it before advancing.", snapshot=snapshot)
            next_day = date.fromisoformat(state["simulated_date"]) + timedelta(days=1)
            received = receive_due(self.session.connection, state["run_id"], next_day)
            notice = f"Advanced one day. Orders received: {received}."
        except Exception:
            notice = "Clock advancement outcome unconfirmed. Check the date and orders before retrying."
        return self.refresh(thread, notice)


def build_ui(session):
    controller = InventoryUI(session)
    with gr.Blocks(title="InventoryAgent", theme=gr.themes.Soft(primary_hue="teal"), analytics_enabled=False) as demo:
        thread = gr.BrowserState(None, storage_key="inventoryagent-exercise2-thread")
        gr.Markdown("# InventoryAgent\nChat with the inventory agent and manage the shared simulation.")
        with gr.Row():
            scenario_now = gr.Textbox(label="Current scenario", interactive=False)
            simulated_date = gr.Textbox(label="Simulated date", interactive=False)
            budget = gr.Textbox(label="Available budget (USD)", interactive=False)
        with gr.Row():
            with gr.Column(scale=3):
                chat = gr.Chatbot(label="Conversation", type="messages", height=420, sanitize_html=True)
                prompt = gr.Textbox(label="Message", placeholder="Ask about inventory or request replenishment", lines=2)
                replenish = gr.Checkbox(label="Allow simulated orders for this turn", value=False)
                cancel_order_id = gr.Textbox(label="Authorize cancellation of this order ID for this turn",
                                             placeholder="Leave blank unless authorizing cancellation")
                send = gr.Button("Send message", variant="primary")
            with gr.Column(scale=2):
                gr.Markdown("### Simulation controls\nReset starts a new shared run and conversation.")
                scenario = gr.Dropdown(["disruption", "anomaly", "consolidation", "budget", "injection"],
                                       label="Scenario to reset")
                reset = gr.Button("Reset scenario", variant="stop")
                advance = gr.Button("Advance one day")
                gr.Markdown("Advancing records today's sales and receives due orders.")
                refresh = gr.Button("Refresh")
                notice = gr.Textbox(label="Status", interactive=False)
        headers = ["Order ID", "Supplier", "Status", "Items", "Total", "Expected", "Sent", "Received",
                   "Cancelled", "Cancellation reason"]
        orders = gr.Dataframe(headers=headers, datatype=["str"] * len(headers), label="Current run orders",
                              interactive=False, wrap=True)
        outputs = [thread, chat, scenario_now, simulated_date, budget, orders, notice]
        events = {"concurrency_id": "inventory-simulation", "concurrency_limit": 1,
                  "show_progress": "full", "api_name": False}
        demo.load(controller.refresh, [thread], outputs, **events)
        refresh.click(controller.refresh, [thread], outputs, **events)
        reset.click(controller.reset, [thread, scenario], outputs, **events)
        advance.click(controller.advance, [thread], outputs, **events)
        def send_message(thread_id, message, allow_orders, cancellation):
            return (*controller.send(thread_id, message, allow_orders, cancellation or None), "")

        inputs = [thread, prompt, replenish, cancel_order_id]
        send.click(send_message, inputs, [*outputs, prompt, cancel_order_id], **events)
        prompt.submit(send_message, inputs, [*outputs, prompt, cancel_order_id], **events)
    return demo.queue()


def main():
    settings = {name: _setting(name) for name in SECRET_NAMES}
    missing = [name for name, value in settings.items() if not value]
    if missing:
        raise SystemExit(f"Configure these environment variables or Colab Secrets: {', '.join(missing)}")
    try:
        session = open_agent(settings)
    except Exception:
        raise SystemExit("Could not open the agent. Check the configured services and checkpoint schema.") from None
    try:
        build_ui(session).launch(server_name="127.0.0.1", share=False, show_error=False)
    finally:
        close_inventory_session(session)


if __name__ == "__main__":
    main()
