"""Verify real Supabase client RPC wire contracts without contacting a database."""

import importlib.util
import json
import unittest
from uuid import uuid4

from inventory_agent import InventoryService
from inventory_agent.notebook import ScenarioResetRejected, reset_scenario


@unittest.skipUnless(
    importlib.util.find_spec("supabase") and importlib.util.find_spec("httpx"),
    "Supabase client dependencies are not installed",
)
class SupabaseClientTests(unittest.TestCase):
    def test_reset_reports_confirmed_safeupdate_rejection(self):
        import httpx
        from supabase import ClientOptions, create_client

        def reject(request):
            self.assertEqual(request.url.path, "/rest/v1/rpc/inventory_reset")
            self.assertEqual(json.loads(request.content), {"p_scenario": "disruption"})
            return httpx.Response(400, json={
                "code": "21000", "message": "DELETE requires a WHERE clause",
                "details": None, "hint": None,
            })

        with httpx.Client(transport=httpx.MockTransport(reject)) as http:
            service = InventoryService(create_client(
                "https://inventory.invalid", "local-test-placeholder",
                ClientOptions(httpx_client=http, auto_refresh_token=False, persist_session=False),
            ))
            with self.assertRaisesRegex(ScenarioResetRejected, "rolled back"):
                reset_scenario(service, "disruption")

    def test_real_client_serializes_deployed_rpc_contract(self):
        import httpx
        from supabase import ClientOptions, create_client

        run, request_id, po, decision = (str(uuid4()) for _ in range(4))
        draft_lines = [{"sku": "PEN", "units": 100}]
        snapshot = {
            "state": {"run_id": run, "budget": 20000, "available_budget": 20000, "spent": 0, "reserved": 0},
            "active_products": [],
        }
        expected = [
            ("inventory_snapshot", {}, snapshot),
            ("inventory_create_draft",
             {"p_run_id": run, "p_request_id": request_id, "p_supplier_id": 2, "p_lines": draft_lines}, po),
            ("inventory_send_order", {"p_run_id": run, "p_po_id": po}, po),
            ("inventory_cancel_order", {"p_run_id": run, "p_po_id": po, "p_reason": "Delay"},
             {"order_id": po, "outcome": "simulated_refund"}),
            ("inventory_record_decision", {"p_run_id": run, "p_decision_id": decision, "p_summary": "Audit."}, decision),
            ("inventory_reset", {"p_scenario": "budget"}, run),
        ]
        requests = iter(expected)

        def handle(request):
            name, payload, result = next(requests)
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.url.host, "inventory.invalid")
            self.assertEqual(request.url.path, f"/rest/v1/rpc/{name}")
            self.assertEqual(json.loads(request.content), payload)
            return httpx.Response(200, json=result)

        with httpx.Client(transport=httpx.MockTransport(handle)) as http:
            options = ClientOptions(httpx_client=http, auto_refresh_token=False, persist_session=False)
            client = create_client("https://inventory.invalid", "local-test-placeholder", options)
            service = InventoryService(client)
            self.assertEqual(service.list_inventory()["state"]["budget"], "20000.00")
            self.assertEqual(service.create_purchase_order(run, 2, draft_lines, request_id), po)
            self.assertEqual(service.send_purchase_order(run, po), po)
            self.assertEqual(service.cancel_order(run, po, " Delay "), {"order_id": po, "outcome": "simulated_refund"})
            self.assertEqual(service.log_decision(run, decision, "Audit."), decision)
            self.assertEqual(reset_scenario(service, "budget"), run)
        self.assertIsNone(next(requests, None))
