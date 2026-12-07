from odoo import api, fields, models
from odoo.tools import _


class LibraryMember(models.Model):
    _name = "library.member"
    _description = "Читач бібліотеки"
    _rec_name = "name"

    name = fields.Char(string="Ім'я та прізвище", required=True)
    membership_number = fields.Char(string="Номер читацького квитка", required=True)
    user_id = fields.Many2one(
        "res.users",
        string="Користувач",
        ondelete="set null",
    )
    loan_ids = fields.One2many(
        "library.loan",
        "member_id",
        string="Видачі",
    )
    active_loan_count = fields.Integer(
        string="Активні видачі",
        compute="_compute_loan_totals",
        store=True,
    )
    total_fines = fields.Float(
        string="Нараховані штрафи (грн)",
        compute="_compute_loan_totals",
        store=True,
        digits=(16, 2),
    )

    @api.depends("loan_ids.state", "loan_ids.fine_amount")
    def _compute_loan_totals(self):
        for member in self:
            member.active_loan_count = len(
                member.loan_ids.filtered(lambda loan: loan.state == "active")
            )
            member.total_fines = sum(member.loan_ids.mapped("fine_amount"))

    _membership_number_unique = models.Constraint(
        "unique(membership_number)",
        _("Номер читацького квитка має бути унікальним."),
    )
    _unique_user = models.Constraint(
        "unique(user_id)",
        _("Користувача можна пов'язати лише з одним читачем бібліотеки."),
    )
