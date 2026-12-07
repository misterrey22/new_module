from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import _

from .loan import _default_fine_rate


class LibraryReturnWizard(models.TransientModel):
    _name = "library.return.wizard"
    _description = "Повернення примірників"

    mode = fields.Selection(
        [
            ("single", "Один примірник"),
            ("multiple", "Вибрані примірники"),
            ("member", "Усі видані примірники читача"),
        ],
        string="Спосіб повернення",
        default="single",
        required=True,
    )
    loan_id = fields.Many2one("library.loan", string="Видача")
    loan_ids = fields.Many2many(
        "library.loan",
        string="Видачі",
        relation="library_return_wizard_loan_rel",
    )
    member_id = fields.Many2one("library.member", string="Читач")
    condition_on_return = fields.Selection(
        [
            ("new", "Новий"),
            ("good", "Добрий"),
            ("damaged", "Пошкоджений"),
        ],
        string="Стан після повернення",
        default="good",
        required=True,
    )
    notes = fields.Text(string="Примітки до повернення")
    overdue_days = fields.Integer(
        string="Днів прострочення",
        compute="_compute_return_totals",
    )
    total_fine = fields.Float(
        string="Орієнтовний штраф (грн)",
        compute="_compute_return_totals",
        digits=(16, 2),
    )

    @api.depends("mode", "loan_id", "loan_ids", "member_id")
    def _compute_return_totals(self):
        for wizard in self:
            today = fields.Date.context_today(wizard)
            fine_rate = _default_fine_rate(wizard.env)
            loans = wizard._get_loans_to_return(raise_if_empty=False)
            loans = loans.filtered(lambda loan: loan.state == "active")
            wizard.overdue_days = sum(
                max((today - loan.due_date).days, 0)
                for loan in loans
                if loan.due_date
            )
            wizard.total_fine = sum(
                max((today - loan.due_date).days, 0) * fine_rate
                for loan in loans
                if loan.due_date
            )

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        active_model = self.env.context.get("active_model")
        active_ids = self.env.context.get("active_ids", [])
        if active_model == "library.loan" and active_ids:
            if len(active_ids) == 1:
                values.setdefault("mode", "single")
                values.setdefault("loan_id", active_ids[0])
            else:
                values.setdefault("mode", "multiple")
                values.setdefault("loan_ids", [(6, 0, active_ids)])
        elif active_model == "library.member":
            active_id = self.env.context.get("active_id")
            if active_id:
                values.setdefault("mode", "member")
                values.setdefault("member_id", active_id)
        return values

    def _get_loans_to_return(self, raise_if_empty=True):
        self.ensure_one()
        if self.mode == "single":
            loans = self.loan_id
        elif self.mode == "multiple":
            loans = self.loan_ids
        elif self.mode == "member" and self.member_id:
            loans = self.env["library.loan"].search(
                [
                    ("member_id", "=", self.member_id.id),
                    ("state", "=", "active"),
                ]
            )
        else:
            loans = self.env["library.loan"]

        if not loans and raise_if_empty:
            raise UserError(_("Виберіть видачу або читача з активними видачами."))
        inactive_loans = loans.filtered(lambda loan: loan.state != "active")
        if inactive_loans and raise_if_empty:
            raise UserError(
                _("Серед вибраних видач є вже повернені. Оновіть список і повторіть дію.")
            )
        return loans

    def action_confirm(self):
        self.ensure_one()
        loans = self._get_loans_to_return()
        return_date = fields.Date.today()
        loans.write(
            {
                "return_date": return_date,
                "return_notes": self.notes,
            }
        )
        loans.mapped("copy_id").write(
            {"condition": self.condition_on_return}
        )
        return {"type": "ir.actions.act_window_close"}
