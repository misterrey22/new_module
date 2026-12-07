from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for model_name, sequence_code in (
        ("library.copy", "library.copy"),
        ("library.loan", "library.loan"),
    ):
        records = env[model_name].search([("name", "in", [False, ""])])
        for record in records:
            name = env["ir.sequence"].next_by_code(sequence_code)
            if name:
                record.name = name
