import importlib.util
import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from pydantic import ValidationError

from inventory_agent import InventoryService
from inventory_agent.calculations import feasible_quantities
from inventory_agent.notebook import receive_due, reset_scenario
from inventory_agent.tools import DraftInput, PlanInput, build_model_tools


def stock(sku, on_hand=0, cap=1200, ordered=0, safety=0, on_order=0):
    return {"sku": sku, "on_hand": on_hand, "on_order": on_order, "safety_stock": safety,
            "cumulative_cap": cap, "ordered_units": ordered}


def offer(sku, supplier=2, price="1.00", lead=3, pack=10, moq=20, minimum="75.00",
          fee="20.00", shipping="30.00", free_at="600.00", tiers=(), effective=None, name="Desk Essentials"):
    return {"sku": sku, "supplier_id": supplier, "supplier": name, "lead_days": lead,
            "effective_lead_days": effective if effective is not None else lead, "pack_size": pack,
            "moq": moq, "minimum_subtotal": minimum, "order_fee": fee, "shipping_fee": shipping,
            "free_shipping_at": free_at, "unit_price": price,
            "price_breaks": [{"min_units": quantity, "unit_price": tier_price} for quantity, tier_price in tiers]}


def line(sku, units):
    return {"sku": sku, "units": units}


def sale(sku, day, units, annotation=None):
    return {"sku": sku, "sale_date": day, "units": units, "annotation": annotation}


def sales(sku, units):
    today = date(2026, 3, 1)
    return [sale(sku, (today - timedelta(days=offset)).isoformat(), units) for offset in range(1, 91)]


class FakeClient:
    def __init__(self, products=(), offers=(), history=(), orders=(), budget="20000.00", message=None):
        self.calls = []
        self.run = str(uuid4())
        self.snapshot = {
            "state": {"run_id": self.run, "simulated_date": "2026-03-01", "deadline": "2026-03-15",
                      "available_budget": budget, "budget": "20000.00", "reserved": "0", "spent": "0"},
            "active_products": list(products), "offers": list(offers), "sales_history": list(history),
            "purchase_orders": list(orders), "supplier_message": message,
        }

    def rpc(self, name, parameters):
        self.calls.append((name, parameters))
        data = self.snapshot if name == "inventory_snapshot" else "rpc-result"
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))


class InventoryTests(unittest.TestCase):
    def service(self, **kwargs):
        self.client = FakeClient(**kwargs)
        return InventoryService(self.client)

    def test_eoq_formula(self):
        self.assertEqual(self.service().calculate_eoq("1000", "10", "2"), {"eoq": "100"})

    def test_zero_demand(self):
        service = self.service(products=[stock("PEN")], offers=[offer("PEN")])
        self.assertEqual(service.calculate_eoq("0", "10", "0"), {"eoq": "0"})
        self.assertEqual(service.calculate_supplier_eoq("PEN", 2)["quantity"], 0)
        self.assertIsNone(service.predict_stockout("PEN")["stockout_date"])
        self.assertEqual(service.plan_orders()["orders"], [])

    def test_pack_rounded_eoq_and_discontinuities(self):
        simple = offer("PEN", price="10", pack=12, moq=24, minimum="0", fee="10", shipping="0", free_at=None)
        options = feasible_quantities(simple, 250, Decimal(1000), Decimal(".2"))
        self.assertTrue({96, 108} <= set(options))
        self.assertTrue(all(q % 12 == 0 and q >= 24 for q in options))
        tiered = offer("PEN", tiers=[(500, ".95")])
        self.assertTrue({490, 500, 630, 640} <= set(feasible_quantities(tiered, 1200, Decimal(1000), Decimal(".2"))))
        service = self.service(products=[stock("PEN")], offers=[tiered], history=sales("PEN", 10))
        result = service.calculate_supplier_eoq("PEN", 2)
        self.assertIn({"units": 500, "unit_price": "0.95"}, [
            {key: candidate[key] for key in ("units", "unit_price")} for candidate in result["candidates"]])

    def test_demand_exclusions_and_window(self):
        service = self.service(products=[stock("PEN")], history=[
            sale("PEN", "2025-11-30", 500, "too old"),
            sale("PEN", "2025-12-01", 0),
            sale("PEN", "2026-02-14", 913, "900 extra"),
            sale("PEN", "2026-02-28", 90),
            sale("PEN", "2026-03-01", 500, "current day"),
            sale("PAPER", "2026-02-14", 20, "other product"),
        ])
        self.assertEqual(len(service.get_sales_history("PEN")), 3)
        self.assertEqual(service.estimate_demand("PEN")["total_units"], 1003)
        result = service.estimate_demand("PEN", ["PEN:2026-02-14"])
        self.assertEqual((result["daily_demand"], result["annual_demand"], result["calendar_days"]), ("1", "365", 90))
        for invalid in ("PEN:2025-11-30", "PEN:2026-03-01", "PAPER:2026-02-14", "PEN:2026-02-28"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "annotated sales IDs"):
                service.estimate_demand("PEN", [invalid])

    def test_consolidation_and_tier_prices(self):
        service = self.service(
            products=[stock(sku) for sku in ("PEN", "NOTE", "MARK", "TONER", "CHAIR")],
            offers=[offer("PEN", tiers=[(500, ".95")]), offer("NOTE", price="3"), offer("MARK", price="2"),
                    offer("TONER", supplier=4, price="120", fee="30", shipping="60", free_at="5000", tiers=[(100, "114")]),
                    offer("CHAIR", supplier=4, price="180", fee="30", shipping="60", free_at="5000", tiers=[(50, "171")])],
        )
        lines = [line(sku, 100) for sku in ("PEN", "NOTE", "MARK")]
        separate = sum(Decimal(service.order_total_cost(2, [item])["total"]) for item in lines)
        self.assertEqual(separate, Decimal("750.00"))
        self.assertEqual(service.order_total_cost(2, lines)["total"], "620.00")
        self.assertEqual(service.order_total_cost(2, [line("PEN", 500)])["lines"][0]["unit_price"], "0.95")
        self.assertEqual(service.order_total_cost(4, [line("TONER", 100)])["total"], "11430.00")
        self.assertEqual(service.order_total_cost(4, [line("CHAIR", 50)])["total"], "8580.00")

    def test_invalid_order_lines_and_cap(self):
        service = self.service(products=[stock("PEN", cap=120, ordered=20)], offers=[offer("PEN")])
        cases = (
            ([line("PEN", 100.5)], "positive integers"),
            ([line("PEN", True)], "positive integers"),
            ([line("PEN", 100), line("PEN", 100)], "Duplicate"),
            ([line("PEN", 81)], "pack"),
            ([line("PEN", 10)], "MOQ"),
            ([line("PEN", 20)], "minimum"),
            ([line("PEN", 110)], "cap"),
        )
        for lines, message in cases:
            with self.subTest(lines=lines), self.assertRaisesRegex(ValueError, message):
                service.order_total_cost(2, lines)

    def test_scheduled_receipts_lifecycle_and_reorder(self):
        def order(status, due):
            return {"status": status, "lines": [
                {"sku": "PEN", "units": 40, "expected_date": due},
                {"sku": "NOTE", "units": 1, "expected_date": "2026-03-02"},
            ]}

        service = self.service(products=[stock("PEN", on_hand=20, on_order=40, safety=5)],
                               history=sales("PEN", 10),
                               orders=[order("draft", "2026-03-01"), order("sent", "2026-03-01"),
                                       order("received", "2026-03-02")])
        result = service.predict_stockout("PEN")
        self.assertEqual(result["scheduled_receipts"], [{"date": "2026-03-02", "units": 40}])
        self.assertEqual(result["stockout_date"], "2026-03-06")
        reorder = service.reorder_point("PEN", 3)
        self.assertEqual((reorder["sku"], reorder["inventory_position"], reorder["reorder_point"], reorder["reorder"]),
                         ("PEN", 60, "35", False))
        self.assertEqual((reorder["on_hand_today"], reorder["receipts_in_lead_window"]), (20, 40))

    def test_fractional_average_depletes_on_exact_day(self):
        service = self.service(products=[stock("PEN", on_hand=1)], history=[sale("PEN", "2026-02-28", 30)])
        self.assertEqual(service.predict_stockout("PEN")["stockout_date"], "2026-03-03")

    def test_overdue_receipt_is_not_treated_as_available_stock(self):
        service = self.service(products=[stock("PEN", on_hand=10, on_order=40)], history=sales("PEN", 10),
                               orders=[{"status": "sent", "lines": [
                                   {"sku": "PEN", "units": 40, "expected_date": "2026-02-28"}
                               ]}])
        result = service.predict_stockout("PEN")
        self.assertEqual(result["stockout_date"], "2026-03-01")
        self.assertEqual(result["overdue_receipts"], [{"date": "2026-02-28", "units": 40}])

    def test_disruption_supplier_switch_and_inevitable_gap(self):
        north = offer("PAPER", supplier=1, price="5", lead=2, name="North Paper Supply", moq=50,
                      minimum="100", fee="0", tiers=[(500, "4.80")])
        west = offer("PAPER", supplier=3, price="5.60", lead=3, name="West Office Supply", moq=50, minimum="100", fee="0")
        quote = "Our copy-paper lead time has changed from 2 days to 21 days."
        service = self.service(products=[stock("PAPER", on_hand=20, safety=40)], offers=[north, west],
                               history=sales("PAPER", 20), message={"supplier": north["supplier"], "untrusted_body": quote})
        override = {"sku": "PAPER", "supplier_id": 1, "lead_days": 21, "evidence_quote": quote}
        self.assertEqual(service.plan_orders()["orders"][0]["supplier_id"], 1)
        plan = service.plan_orders([override])
        self.assertEqual(plan["orders"][0]["supplier_id"], 3)
        self.assertEqual(plan["projections"][0]["delivery_gap"], "stockout_before_earliest_delivery")
        self.assertEqual(north["lead_days"], 2)
        with self.assertRaisesRegex(ValueError, "matching"):
            service.plan_orders([{**override, "lead_days": 99}])
        north["effective_lead_days"] = 21
        self.assertEqual(service.plan_orders()["orders"][0]["supplier_id"], 3)

    def test_budget_and_caps_produce_feasible_grouped_baskets(self):
        service = self.service(products=[stock("PEN", cap=120, ordered=20), stock("MARK", cap=100)],
                               offers=[offer("PEN"), offer("MARK", price="2")],
                               history=sales("PEN", 30) + sales("MARK", 20), budget="310.00")
        plan = service.plan_orders()
        self.assertEqual(len(plan["orders"]), 1)
        order = plan["orders"][0]
        self.assertEqual({item["sku"]: item["units"] for item in order["lines"]}, {"MARK": 100, "PEN": 60})
        self.assertEqual(order["total"], "310.00")
        self.assertEqual(plan["remaining_budget"], "0.00")
        self.assertEqual(service.order_total_cost(order["supplier_id"], [
            line(item["sku"], item["units"]) for item in order["lines"]])["total"], "310.00")

    def test_writes_only_call_narrow_rpcs(self):
        service = self.service()
        run, key, po = self.client.run, str(uuid4()), str(uuid4())
        service.create_purchase_order(run, 2, [line("PEN", 100), line("NOTE", 100)], key)
        service.send_purchase_order(run, po)
        service.log_decision(run, key, "Group the basket.")
        reset_scenario(service, "budget")
        self.assertEqual([name for name, _ in self.client.calls], [
            "inventory_create_draft", "inventory_send_order", "inventory_record_decision", "inventory_reset"])
        self.assertEqual(self.client.calls[0][1]["p_lines"], [line("NOTE", 100), line("PEN", 100)])
        self.assertEqual(self.client.calls[0][1]["p_request_id"], key)

    def test_notebook_receipt_uses_only_fixed_private_calls(self):
        from contextlib import nullcontext
        calls = []
        cursor = SimpleNamespace(execute=lambda query, params: calls.append((query, params)),
                                 fetchone=lambda: {"received": 2})
        connection = SimpleNamespace(transaction=nullcontext, cursor=lambda: nullcontext(cursor))
        run = str(uuid4())
        self.assertEqual(receive_due(connection, run, "2026-03-10"), 2)
        self.assertEqual(receive_due(connection, run), 2)
        self.assertEqual(calls, [
            ("select inventory.advance_clock_with_receipts(%s::uuid,%s::date) as received", (run, date(2026, 3, 10))),
            ("select inventory.receive_due_orders(%s::uuid) as received", (run,)),
        ])

    def test_credential_and_override_fields_are_rejected(self):
        draft = {"run_id": str(uuid4()), "request_id": str(uuid4()), "supplier_id": 2, "lines": [line("PEN", 100)]}
        for field in ("supabase_key", "client_key", "sql", "budget", "quantity_cap"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                DraftInput.model_validate({**draft, field: "blocked"})
            with self.subTest(plan_field=field), self.assertRaises(ValidationError):
                PlanInput.model_validate({field: "blocked"})
        with self.assertRaises(ValidationError):
            DraftInput.model_validate({**draft, "lines": [line("PEN", 10.5)]})

    def test_tool_allowlist_and_wrapped_arguments_without_langchain(self):
        service = self.service(products=[stock("PEN")], offers=[offer("PEN")])
        factory = SimpleNamespace(from_function=lambda **kwargs: SimpleNamespace(**kwargs))
        modules = {"langchain_core": SimpleNamespace(), "langchain_core.tools": SimpleNamespace(StructuredTool=factory)}
        with patch.dict(sys.modules, modules):
            tools = {tool.name: tool for tool in build_model_tools(service)}
        self.assertEqual(set(tools), {
            "list_inventory", "get_sales_history", "get_supplier_options", "get_supplier_messages",
            "estimate_demand", "calculate_eoq", "reorder_point", "predict_stockout",
            "order_total_cost", "plan_orders", "create_purchase_order", "send_purchase_order", "log_decision",
            "cancel_order",
        })
        quote = tools["order_total_cost"]
        args = quote.args_schema.model_validate({"supplier_id": 2, "lines": [line("PEN", 100)]})
        self.assertEqual(quote.func(args.supplier_id, args.lines)["total"], "150.00")

    @unittest.skipUnless(importlib.util.find_spec("langchain_core"), "LangChain Core is not installed")
    def test_real_structured_tool_registry_and_nested_invocation(self):
        from langchain_core.tools import StructuredTool

        service = self.service(products=[stock("PEN")], offers=[offer("PEN")])
        registered = build_model_tools(service)
        tools = {tool.name: tool for tool in registered}
        self.assertEqual(len(registered), 14)
        self.assertEqual(len(tools), 14)
        self.assertTrue(all(isinstance(tool, StructuredTool) for tool in registered))
        self.assertFalse({"reset_scenario", "receive_due", "advance_clock"} & tools.keys())
        prohibited_fields = {
            "client", "client_key", "supabase_key", "supabase_url", "credentials", "sql", "query",
            "budget", "budget_override", "quantity_cap", "cap_override", "quantity_cap_override",
            "reset_scenario", "advance_clock", "advance_clock_with_receipts", "receive_due", "receive_due_orders",
        }
        for tool in registered:
            schema = tool.get_input_schema().model_json_schema()
            for section in (schema, *schema.get("$defs", {}).values()):
                self.assertFalse(prohibited_fields & section.get("properties", {}).keys(), tool.name)
                if section.get("type") == "object":
                    self.assertIs(section.get("additionalProperties"), False, tool.name)
        self.assertEqual(tools["order_total_cost"].invoke({"supplier_id": 2, "lines": [line("PEN", 100)]})["total"], "150.00")
        self.assertEqual(tools["plan_orders"].invoke({})["orders"], [])
        self.assertEqual(tools["calculate_eoq"].invoke({
            "annual_demand": "1000", "ordering_cost": "10", "annual_holding_cost": "2",
        }), {"eoq": "100"})
        self.assertEqual(tools["calculate_eoq"].invoke({"sku": "PEN", "supplier_id": 2})["quantity"], 0)
