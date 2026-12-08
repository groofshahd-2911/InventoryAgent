We are extending the existing InventoryAgent project for Exercise 2.

Implement Task 1 only: A Gradio UI.

Before implementing:
- Inspect the existing repository, README, AGENTS.md if present, migrations, tests, notebook, and previous prompts.
- Check the current Git status.
- Create a new branch named exercise-2 without overwriting existing work.
- Save this complete prompt as prompts/05_gradio_ui.md.
- Preserve all existing Exercise 1 functionality.

Requirements:

1. Build a Gradio browser interface connected to the same LangGraph agent, tools, and Supabase database used by the existing notebook.

2. Reuse the existing functions in inventory_agent.py:
   - open_agent
   - new_thread_id
   - turn_config
   - run_turn

3. Implement persistent conversation identity and checkpoint handling so that refreshing the browser continues the same conversation.

4. Provide a scenario selector and a reset button for the human user.

5. Provide a human-controlled button to advance the simulated clock.

6. Reset and clock advancement must NEVER be exposed as tools available to the model.

7. Display the following live simulation information:
   - Current simulated date
   - Remaining available budget
   - Orders belonging to the current run
   - Order status and relevant order details

8. Refresh the displayed information after every agent response, scenario reset, and clock advancement.

9. Show a loading or processing indicator while the agent is working, and handle errors clearly.

10. Read all credentials from environment variables or Colab Secrets.
    Never expose credentials in the UI, source code, notebook outputs, or logs.

11. Update dependencies and README with instructions for running the Gradio interface.

12. Add tests covering:
    - Conversation persistence after page reload
    - Scenario reset
    - Clock advancement
    - Dashboard refresh
    - Isolation of simulation controls from model tools

13. Follow the existing database migration rules if any database changes are required. Never modify previously applied migrations.

After implementation:
- Run python -m pytest -q.
- Regenerate the existing Colab notebook.
- Validate the regenerated notebook.
- Verify the Gradio interface where the environment permits.
- Document actual test results and any failures.
- Check that no credentials are exposed.

Do not implement Tasks 2 through 5 yet.
Do not push changes to GitHub yet.

Return a summary of:
- Git branch
- Files created and modified
- Implemented functionality
- Test results
- Notebook validation results
- How to launch the Gradio UI
- Any remaining problems

Do not claim successful verification for checks that were not actually performed.
