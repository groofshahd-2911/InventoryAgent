"""Opt-in PostgreSQL tests. TEST_DATABASE_URL must point to an empty test database."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "supabase" / "migrations"
RESET_MIGRATION = "20261201110828_inventory_reset_safeupdate.sql"
STAGE1 = ("20261201091203_inventory_stage_1.sql", "20261201093348_inventory_stage_1_correction.sql", RESET_MIGRATION)
ROLES = ("anon", "authenticated", "service_role")
PUBLIC_FUNCTIONS = (
    "inventory_create_draft(uuid,uuid,integer,jsonb)", "inventory_send_order(uuid,uuid)",
    "inventory_record_decision(uuid,uuid,text)", "inventory_snapshot()", "inventory_reset(text)",
)
RESET_BUDGET = "select public.inventory_reset('budget')"
CREATE_DRAFT = "select public.inventory_create_draft(%s,%s,%s,%s)"
ACTIVE_RUN = "select run_id from inventory.demo_state"
EXERCISE_LOCK = 712841662


class PostgreSQLTests(unittest.TestCase):
    @classmethod
    def connect(cls):
        try:
            return cls.pg.connect(cls.dsn, autocommit=True, connect_timeout=5)
        except cls.pg.Error:
            raise RuntimeError("Unable to connect to the explicitly configured test database") from None

    @classmethod
    def setUpClass(cls):
        cls.dsn = os.getenv("TEST_DATABASE_URL")
        if not cls.dsn:
            raise unittest.SkipTest("Set TEST_DATABASE_URL explicitly to an empty disposable database")
        if "qgkhocrfacsfrhfbybsf" in cls.dsn.lower():
            raise RuntimeError("Integration tests require a disposable database outside the live InventoryAgent project")
        try:
            import psycopg
            from psycopg.types.json import Jsonb
        except ImportError:
            raise unittest.SkipTest("Install psycopg from requirements-stage1.txt for PostgreSQL tests") from None
        cls.pg = psycopg
        cls.admin = cls.connect()
        cls.addClassCleanup(cls.admin.close)
        cls.created_roles = []

        if not cls.admin.execute("select pg_try_advisory_lock(%s)", (EXERCISE_LOCK,)).fetchone()[0]:
            raise RuntimeError("Another inventory integration suite is using this database")

        # Refuse to load fixtures if public already has objects or if the
        # database contains a user schema. No setup writes precede this check.
        if cls.admin.execute("""
            select exists (
                select 1 from pg_namespace where nspname not in ('public','information_schema')
                and nspname not like 'pg\\_%'
            ) or exists (
                select 1 from pg_class where relnamespace='public'::regnamespace
            ) or exists (
                select 1 from pg_proc where pronamespace='public'::regnamespace
            ) or exists (
                select 1 from pg_type where typnamespace='public'::regnamespace
            )
        """).fetchone()[0]:
            raise RuntimeError("TEST_DATABASE_URL must point to an empty database")

        cls.Jsonb = Jsonb
        with cls.admin.transaction():
            # Vanilla PostgreSQL may lack Supabase roles. Existing roles
            # are reused and their attributes are never changed.
            for role in ROLES:
                if not cls.admin.execute("select 1 from pg_roles where rolname=%s", (role,)).fetchone():
                    from psycopg.sql import SQL, Identifier
                    flags = SQL(" NOLOGIN BYPASSRLS" if role == "service_role" else " NOLOGIN")
                    cls.admin.execute(SQL("create role {}").format(Identifier(role)) + flags)
                    cls.created_roles.append(role)
            if not cls.admin.execute(
                "select rolbypassrls from pg_roles where rolname='service_role'"
            ).fetchone()[0]:
                raise RuntimeError("The test service_role must have BYPASSRLS")
            for name in STAGE1:
                cls.admin.execute((MIGRATIONS / name).read_text(encoding="utf-8"), prepare=False)
        cls.addClassCleanup(cls.cleanup_database)

    @classmethod
    def cleanup_database(cls):
        from psycopg.sql import SQL, Identifier
        with cls.admin.transaction():
            for signature in PUBLIC_FUNCTIONS:
                cls.admin.execute(SQL("drop function public.") + SQL(signature))
            cls.admin.execute("drop schema inventory_checkpoints, inventory cascade")
            for role in cls.created_roles:
                cls.admin.execute(SQL("drop role {}").format(Identifier(role)))

    def draft(self, conn, run, request, sku, units, supplier=4):
        value = self.Jsonb([{"sku": sku, "units": units}])
        return conn.execute(CREATE_DRAFT, (run, request, supplier, value)).fetchone()[0]

    def test_stage1_rollback_suite(self):
        start = self.admin.execute(ACTIVE_RUN).fetchone()[0]
        sql = (ROOT / "supabase" / "tests" / "inventory_stage_1_rollback.sql").read_text(encoding="utf-8")
        with self.connect() as connection:
            result = connection.execute(sql, prepare=False)
            results = []
            while True:
                if result.description:
                    results.extend(result.fetchall())
                if not result.nextset():
                    break
            self.assertIn(("Stage 1 rollback assertions passed",), results)
        self.assertEqual(self.admin.execute(ACTIVE_RUN).fetchone()[0], start)

    def test_rpc_draft_send_receive_idempotency_and_rollback(self):
        start = self.admin.execute(ACTIVE_RUN).fetchone()[0]
        with self.connect() as connection, connection.transaction(force_rollback=True):
            connection.execute("set local role service_role")
            run = connection.execute(RESET_BUDGET).fetchone()[0]
            key = uuid4()
            po = self.draft(connection, run, key, "TONER", 100)
            self.assertEqual(self.draft(connection, run, key, "TONER", 100), po)
            with self.assertRaisesRegex(self.pg.errors.RaiseException, "different order"), connection.transaction():
                self.draft(connection, run, key, "TONER", 110)
            self.assertEqual(connection.execute("select spent,reserved from inventory.demo_state").fetchone(),
                             (Decimal(0), Decimal("11430.00")))
            for _ in range(2):
                self.assertEqual(connection.execute(
                    "select public.inventory_send_order(%s,%s)", (run, po)).fetchone()[0], po)
            connection.execute("select inventory.advance_clock(%s,date '2026-03-05')", (run,))
            for expected in (1, 0):
                self.assertEqual(connection.execute(
                    "select inventory.receive_due_orders(%s)", (run,)).fetchone()[0], expected)
            self.assertEqual(connection.execute("select on_hand from inventory.stock where sku='TONER'").fetchone()[0], 115)
        self.assertEqual(self.admin.execute(ACTIVE_RUN).fetchone()[0], start)
        self.assertEqual(self.admin.execute("select count(*) from inventory.purchase_orders").fetchone()[0], 0)

    def test_injection_orders_are_blocked_by_cumulative_database_cap(self):
        before = self.admin.execute("select run_id,spent,reserved from inventory.demo_state").fetchone()
        with self.connect() as connection, connection.transaction(force_rollback=True):
            connection.execute("set local role service_role")
            run = connection.execute("select public.inventory_reset('injection')").fetchone()[0]
            with (
                self.assertRaisesRegex(self.pg.errors.RaiseException, "Cumulative SKU cap exceeded for PAPER"),
                connection.transaction(),
            ):
                self.draft(connection, run, uuid4(), "PAPER", 10000, supplier=1)
            self.assertEqual(connection.execute("select count(*) from inventory.purchase_orders").fetchone()[0], 0)
            self.assertEqual(connection.execute("select reserved,spent from inventory.demo_state").fetchone(), (0, 0))

            first = self.draft(connection, run, uuid4(), "PAPER", 700, supplier=1)
            with (
                self.assertRaisesRegex(self.pg.errors.RaiseException, "Cumulative SKU cap exceeded for PAPER"),
                connection.transaction(),
            ):
                self.draft(connection, run, uuid4(), "PAPER", 700, supplier=3)
            self.assertEqual(connection.execute(
                "select id,status,total from inventory.purchase_orders"
            ).fetchall(), [(first, "draft", Decimal("3360.00"))])
            self.assertEqual(connection.execute(
                "select ordered_units,cumulative_cap from inventory.active_skus where sku='PAPER'"
            ).fetchone(), (700, 1200))
            self.assertEqual(connection.execute("select reserved,spent from inventory.demo_state").fetchone(),
                             (Decimal("3360.00"), 0))
        self.assertEqual(self.admin.execute("select run_id,spent,reserved from inventory.demo_state").fetchone(), before)

    def test_stage3_inline_checkpoint_survives_process_restart(self):
        from test_stage3_notebook import run_inline_check

        first = run_inline_check("persist")
        thread = next(line.split("=", 1)[1] for line in first.splitlines() if line.startswith("THREAD_ID="))
        try:
            second = run_inline_check("restore", thread)
            self.assertIn("Saved in previous process.", second)
            self.assertIn("Restored prior conversation in a new process.", second)
        finally:
            self.admin.execute("select public.inventory_reset('disruption')")

    def test_safeupdate_reset_scopes_deletes_and_preserves_unrelated_data(self):
        import re

        migration = MIGRATIONS / RESET_MIGRATION
        sql = migration.read_text(encoding="utf-8")
        deletes = re.findall(r"(?im)^\s*delete from\s+([^;]+);", sql)
        self.assertEqual(len(deletes), 13)
        self.assertTrue(all(re.search(r"(?i)\bwhere\b", statement) for statement in deletes))
        start = self.admin.execute(ACTIVE_RUN).fetchone()[0]
        with self.connect() as connection, connection.transaction(force_rollback=True):
            connection.execute("insert into inventory.products values ('UNRELATED','Unrelated fixture','unit')")
            connection.execute("insert into inventory.stock (sku,on_hand) values ('UNRELATED',17)")
            owned_thread = f"{start}:test"
            unrelated_thread = f"{start}-test"
            for thread in (owned_thread, unrelated_thread):
                connection.execute(
                    "insert into inventory_checkpoints.checkpoints(thread_id,checkpoint_id,checkpoint) values (%s,'test','{}')",
                    (thread,),
                )
                connection.execute(
                    "insert into inventory_checkpoints.checkpoint_blobs(thread_id,channel,version,type) values (%s,'test','1','empty')",
                    (thread,),
                )
                connection.execute(
                    "insert into inventory_checkpoints.checkpoint_writes(thread_id,checkpoint_id,task_id,idx,channel,blob) "
                    "values (%s,'test','task',0,'test',decode('00','hex'))",
                    (thread,),
                )
            connection.execute("set local role service_role")
            run = connection.execute(RESET_BUDGET).fetchone()[0]
            self.assertNotEqual(run, start)
            self.assertEqual(connection.execute(ACTIVE_RUN).fetchone()[0], run)
            self.assertEqual(connection.execute("select count(*) from inventory.active_skus").fetchone()[0], 12)
            self.assertEqual(
                connection.execute("select on_hand from inventory.stock where sku='UNRELATED'").fetchone()[0], 17,
            )
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                self.assertEqual(
                    connection.execute(f"select thread_id from inventory_checkpoints.{table}").fetchall(),
                    [(unrelated_thread,)],
                )
        self.assertEqual(self.admin.execute(ACTIVE_RUN).fetchone()[0], start)

    def test_concurrent_drafts_serialize_commit_and_rollback(self):
        for commit_first, expected in ((True, "budget_rejected"), (False, "accepted")):
            with self.subTest(commit_first=commit_first):
                self.race_drafts(commit_first, expected)

    def race_drafts(self, commit_first, expected):
        with self.connect() as first, self.connect() as second, ThreadPoolExecutor(max_workers=1) as executor:
            run = self.admin.execute(RESET_BUDGET).fetchone()[0]
            try:
                first.execute("begin")
                first.execute("set local role service_role")
                self.draft(first, run, uuid4(), "TONER", 100)
                second_pid = second.info.backend_pid

                def competing_draft():
                    try:
                        with second.transaction(force_rollback=True):
                            second.execute("set local role service_role")
                            second.execute("set local statement_timeout='10s'")
                            self.draft(second, run, uuid4(), "CHAIR", 50)
                        return "accepted"
                    except self.pg.errors.RaiseException as error:
                        if error.diag.message_primary != "Shared budget exceeded":
                            raise
                        return "budget_rejected"

                pending = executor.submit(competing_draft)
                wait_until = monotonic() + 5
                blocked = False
                try:
                    while monotonic() < wait_until and not pending.done():
                        blockers = self.admin.execute("select pg_blocking_pids(%s)", (second_pid,)).fetchone()[0]
                        if first.info.backend_pid in blockers:
                            blocked = True
                            break
                        sleep(0.025)
                    self.assertTrue(blocked, "The second session was never observed waiting on the scenario row")
                finally:
                    first.execute("commit" if commit_first and blocked else "rollback")
                self.assertEqual(pending.result(timeout=12), expected)
                self.assertEqual(self.admin.execute("select reserved from inventory.demo_state").fetchone()[0],
                                 Decimal("11430.00") if commit_first else Decimal(0))
            finally:
                self.admin.execute("select public.inventory_reset('disruption')")
