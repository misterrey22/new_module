from datetime import timedelta

from odoo import fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import _

from .loan import LOAN_PERIOD_DAYS


class LibraryIssueWizard(models.TransientModel):
    _name = "library.issue.wizard"
    _description = "Масова видача книг"

    member_id = fields.Many2one(
        "library.member",
        string="Читач",
        required=True,
    )
    loan_date = fields.Date(
        string="Дата видачі",
        default=fields.Date.today,
        required=True,
    )
    due_date = fields.Date(
        string="Термін повернення",
        default=lambda self: fields.Date.today() + timedelta(days=LOAN_PERIOD_DAYS),
        required=True,
    )
    copy_ids = fields.Many2many(
        "library.copy",
        string="Примірники",
        relation="library_issue_wizard_copy_rel",
        domain="[('status', '=', 'available')]",
        required=True,
    )

    def action_confirm(self):
        self.ensure_one()
        if not self.copy_ids:
            raise UserError(_("Виберіть хоча б один доступний примірник."))
        today = fields.Date.context_today(self)
        if self.loan_date > today:
            raise ValidationError(_("Дата видачі не може бути в майбутньому."))
        period_days = (self.due_date - self.loan_date).days
        if period_days <= 0:
            raise ValidationError(
                _("Термін повернення має бути пізніше за дату видачі.")
            )

        unavailable_copies = self.copy_ids.filtered(
            lambda copy: copy.status != "available"
        )
        if unavailable_copies:
            raise UserError(
                _("Один або кілька вибраних примірників уже видані. Оновіть список.")
            )

        self.env["library.loan"].create(
            [
                {
                    "copy_id": copy.id,
                    "member_id": self.member_id.id,
                    "loan_date": self.loan_date,
                    "loan_period_days": period_days,
                }
                for copy in self.copy_ids
            ]
        )
        return {"type": "ir.actions.act_window_close"}
