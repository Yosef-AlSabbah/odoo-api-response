"""Uninstall the modules and check that nothing stays in the database.

Run it with the Odoo shell, on a database that can be thrown away::

    odoo-bin shell -d DATABASE --no-http < scripts/check_uninstall.py
"""

import sys

# ``env`` is provided by the Odoo shell.
MODULES = ("standardized_responses", "standardized_responses_example", "test_standardized_responses")

env["ir.module.module"].search([("name", "=", "standardized_responses")]).button_immediate_uninstall()  # noqa: F821

cr = env.cr  # noqa: F821
cr.execute("SELECT name FROM ir_module_module WHERE name IN %s AND state != 'uninstalled'", [MODULES])
left = [f"module {name}" for (name,) in cr.fetchall()]
cr.execute("SELECT module, name FROM ir_model_data WHERE module IN %s", [MODULES])
left += [f"record {module}.{name}" for module, name in cr.fetchall()]
cr.execute("SELECT tablename FROM pg_tables WHERE tablename LIKE 'test_standardized%'")
left += [f"table {name}" for (name,) in cr.fetchall()]

print("Left after uninstalling:", ", ".join(left) or "nothing")
sys.stdout.flush()
sys.exit(1 if left else 0)
