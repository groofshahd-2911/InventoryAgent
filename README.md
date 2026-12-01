# InventoryAgent

A simulated office-supply purchasing agent for Google Colab. Start with the [Stage 3 notebook](inventory_agent_stage3.ipynb), then see the [final report](REPORT.md) and the [five saved scenario results](scenario_results/).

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
