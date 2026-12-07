import logging
from datetime import date, timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import _


LOAN_PERIOD_DAYS = 14
FINE_PER_DAY = 5.0
_logger = logging.getLogger(__name__)


def _default_fine_rate(env):
    return float(
        env["ir.config_parameter"].sudo().get_param(
            "library_rental.fine_per_day",
            FINE_PER_DAY,
        )
    )


class LibraryLoan(models.Model):
    _name = "library.loan"
    _description = "Видача книги"

    def _compute_display_name(self):
        for loan in self:
            book_name = loan.copy_id.book_id.name or _("Книга без назви")
            loan.display_name = _("Видача №%(loan_id)s — %(book)s") % {
                "loan_id": loan.id if isinstance(loan.id, int) else _("Новий запис"),
                "book": book_name,
            }

    copy_id = fields.Many2one(
        "library.copy",
        required=True,
        ondelete="restrict",
        string="Примірник",
    )
    member_id = fields.Many2one(
        "library.member",
        required=True,
        ondelete="restrict",
        string="Читач",
    )
    book_author = fields.Char(
        related="copy_id.book_id.author",
        string="Автор книги",
    )
    loan_date = fields.Date(string="Дата видачі", default=fields.Date.today, required=True)
    loan_period_days = fields.Integer(
        string="Тривалість видачі (днів)",
        default=LOAN_PERIOD_DAYS,
        required=True,
    )
    due_date = fields.Date(
        string="Термін повернення",
        compute="_compute_due_date",
        store=True,
    )
    fine_amount = fields.Float(
        string="Сума штрафу (грн)",
        compute="_compute_fine_amount",
        store=True,
        digits=(16, 2),
    )
    fine_rate = fields.Float(
        string="Ставка штрафу за день (грн)",
        default=lambda self: _default_fine_rate(self.env),
        required=True,
        digits=(16, 2),
    )
    is_overdue = fields.Boolean(
        string="Прострочено",
        compute="_compute_is_overdue",
        store=False,
        search="_search_is_overdue",
    )
    display_status = fields.Selection(
        [
            ("active", "Активна"),
            ("overdue", "Прострочена"),
            ("returned", "Повернена"),
        ],
        string="Статус видачі",
        compute="_compute_display_status",
        store=False,
    )
    return_date = fields.Date(string="Дата фактичного повернення")
    return_notes = fields.Text(string="Примітки до повернення")
    state = fields.Selection(
        [
            ("active", "Активна"),
            ("returned", "Повернена"),
        ],
        string="Статус",
        default="active",
        required=True,
        readonly=True,
    )

    @api.model
    def _cron_check_overdue_loans(self):
        loans = self.search([
            ("state", "=", "active"),
            ("due_date", "<", fields.Date.today()),
        ])

        for loan in loans:
            try:
                with self.env.cr.savepoint():
                    _logger.warning(
                        "Overdue loan #%s: copy %s, member %s, due %s",
                        loan.id,
                        loan.copy_id.display_name,
                        loan.member_id.display_name,
                        loan.due_date,
                    )
            except Exception as exc:
                _logger.exception(
                    "Failed to process overdue loan #%s: %s",
                    loan.id,
                    exc,
                )

    @api.depends("loan_date", "loan_period_days")
    def _compute_due_date(self):
        for loan in self:
            loan.due_date = (
                loan.loan_date + timedelta(days=loan.loan_period_days)
                if isinstance(loan.loan_date, date) and loan.loan_period_days
                else False
            )

    @api.depends("return_date", "due_date", "fine_rate")
    def _compute_fine_amount(self):
        for loan in self:
            return_date = loan.return_date
            due_date = loan.due_date
            if (
                isinstance(return_date, date)
                and isinstance(due_date, date)
                and return_date > due_date
            ):
                loan.fine_amount = (return_date - due_date).days * loan.fine_rate
            else:
                loan.fine_amount = 0.0

    # Non-stored: used for dynamic UI highlighting, not searching or aggregation.
    @api.depends("state", "due_date", "return_date")
    def _compute_is_overdue(self):
        for loan in self:
            today = fields.Date.today()
            loan.is_overdue = bool(
                loan.due_date
                and (
                    (
                        loan.state == "active"
                        and not loan.return_date
                        and isinstance(loan.due_date, date)
                        and loan.due_date < today
                    )
                    or (
                        isinstance(loan.return_date, date)
                        and isinstance(loan.due_date, date)
                        and loan.return_date > loan.due_date
                    )
                )
            )

    @api.model
    def _search_is_overdue(self, operator, value):
        if operator not in ("=", "!="):
            raise NotImplementedError(_("Для ознаки прострочення доступні лише «=» та «!=»."))
        is_overdue = bool(value)
        if operator == "!=":
            is_overdue = not is_overdue
        today = fields.Date.today()
        if is_overdue:
            return [
                "|",
                "&",
                ("state", "=", "active"),
                ("due_date", "<", today),
                "&",
                ("state", "=", "returned"),
                ("fine_amount", ">", 0),
            ]
        return [
            "|",
            "&",
            ("state", "=", "active"),
            "|",
            ("due_date", "=", False),
            ("due_date", ">=", today),
            "&",
            ("state", "=", "returned"),
            ("fine_amount", "<=", 0),
        ]

    @api.depends("state", "return_date", "due_date")
    def _compute_display_status(self):
        today = fields.Date.today()
        for loan in self:
            if (
                isinstance(loan.return_date, date)
                and isinstance(loan.due_date, date)
                and loan.return_date > loan.due_date
            ):
                loan.display_status = "overdue"
            elif loan.return_date or loan.state == "returned":
                loan.display_status = "returned"
            elif (
                loan.state == "active"
                and loan.due_date
                and loan.due_date < today
            ):
                loan.display_status = "overdue"
            else:
                loan.display_status = "active"

    @api.onchange("copy_id")
    def _onchange_copy_id(self):
        """This is only a UI hint; the actual protection is the @api.constrains."""
        if not self.copy_id:
            return {}
        # New records have a NewId and are not in the database; persisted edits
        # use _origin.id to exclude the existing row from the search.
        origin_id = self._origin.id
        domain = [
            ("copy_id", "=", self.copy_id.id),
            ("state", "=", "active"),
        ]
        if origin_id:
            domain.append(("id", "!=", origin_id))
        duplicate = self.sudo().search(domain, limit=1)
        if duplicate:
            return {
                "warning": {
                    "title": _("Увага!"),
                    "message": _("Цей примірник уже видано іншому читачеві."),
                }
            }
        return {}

    @api.onchange("loan_date", "return_date")
    def _onchange_dates_not_in_future(self):
        for loan in self:
            today = fields.Date.context_today(loan)
            if isinstance(loan.loan_date, date) and loan.loan_date > today:
                return {
                    "warning": {
                        "title": _("Некоректна дата"),
                        "message": _("Дата видачі не може бути в майбутньому."),
                    }
                }
            if isinstance(loan.return_date, date) and loan.return_date > today:
                return {
                    "warning": {
                        "title": _("Некоректна дата"),
                        "message": _("Дата повернення не може бути в майбутньому."),
                    }
                }
        return {}

    def _lock_active_loan_copies(self, copy_ids):
        """Serialize active-loan writes per copy to close the concurrent-create race."""
        copy_ids = sorted(set(copy_ids))
        if copy_ids:
            self.env.cr.execute(
                """
                SELECT id
                FROM library_copy
                WHERE id = ANY(%s)
                ORDER BY id
                FOR UPDATE
                """,
                [copy_ids],
            )

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(vals) for vals in vals_list]
        for vals in vals_list:
            vals["state"] = "returned" if vals.get("return_date") else "active"
        active_copy_ids = [
            vals["copy_id"]
            for vals in vals_list
            if vals.get("copy_id")
            and vals.get("state", "active") == "active"
        ]
        self._lock_active_loan_copies(active_copy_ids)
        return super().create(vals_list)

    def write(self, vals):
        vals = dict(vals)
        if vals.get("return_date") and "fine_rate" not in vals:
            vals["fine_rate"] = _default_fine_rate(self.env)
        if "state" in vals and not ({"loan_date", "return_date"} & vals.keys()):
            for loan in self:
                expected_state = "returned" if loan.return_date else "active"
                if vals["state"] != expected_state:
                    raise ValidationError(
                        _("Статус видачі встановлюється автоматично.")
                    )
        if not ({"loan_date", "return_date", "state"} & vals.keys()):
            active_copy_ids = [
                vals.get("copy_id", loan.copy_id.id)
                for loan in self
                if "copy_id" in vals and loan.state == "active"
            ]
            self._lock_active_loan_copies(active_copy_ids)
            return super().write(vals)

        grouped_loans = {}
        for loan in self:
            return_date = vals.get("return_date", loan.return_date)
            target_state = "returned" if return_date else "active"
            grouped_loans.setdefault(target_state, self.browse())
            grouped_loans[target_state] |= loan

        for target_state, loans in grouped_loans.items():
            write_values = dict(vals, state=target_state)
            target_copy_ids = [
                write_values.get("copy_id", loan.copy_id.id)
                for loan in loans
                if target_state == "active"
            ]
            self._lock_active_loan_copies(target_copy_ids)
            super(LibraryLoan, loans).write(write_values)
        return True

    @api.constrains("copy_id", "state")
    def _check_one_active_loan_per_copy(self):
        for loan in self:
            if loan.state != "active" or not loan.copy_id:
                continue
            duplicate = self.sudo().search(
                [
                    ("copy_id", "=", loan.copy_id.id),
                    ("state", "=", "active"),
                    ("id", "!=", loan.id),
                ],
                limit=1,
            )
            if duplicate:
                raise ValidationError(
                    _("Для одного примірника дозволена лише одна активна видача.")
                )

    @api.constrains("return_date", "state")
    def _check_returned_loan_state(self):
        for loan in self:
            if loan.return_date and loan.state != "returned":
                raise ValidationError(
                    _("Видача із датою повернення має бути позначена як повернена.")
                )

    @api.constrains("loan_date", "due_date")
    def _check_due_date_after_loan_date(self):
        for loan in self:
            loan_date = loan.loan_date
            due_date = loan.due_date
            if (
                isinstance(loan_date, date)
                and isinstance(due_date, date)
                and due_date <= loan_date
            ):
                raise ValidationError(
                    _("Термін повернення має бути пізніше за дату видачі.")
                )

    @api.constrains("loan_period_days")
    def _check_loan_period_days(self):
        for loan in self:
            if loan.loan_period_days <= 0:
                raise ValidationError(_("Тривалість видачі має бути більшою за нуль."))

    @api.constrains("fine_rate")
    def _check_fine_rate(self):
        for loan in self:
            if loan.fine_rate < 0:
                raise ValidationError(_("Ставка штрафу не може бути від'ємною."))

    @api.constrains("loan_date", "return_date")
    def _check_return_date_not_before_loan_date(self):
        for loan in self:
            loan_date = loan.loan_date
            return_date = loan.return_date
            if (
                isinstance(loan_date, date)
                and isinstance(return_date, date)
                and return_date < loan_date
            ):
                raise ValidationError(
                    _("Дата повернення не може бути раніше дати видачі.")
                )

    @api.constrains("loan_date")
    def _check_loan_date_not_in_future(self):
        for loan in self:
            today = fields.Date.context_today(loan)
            if isinstance(loan.loan_date, date) and loan.loan_date > today:
                raise ValidationError(
                    _("Дата видачі не може бути в майбутньому.")
                )

    @api.constrains("return_date")
    def _check_return_date_not_in_future(self):
        for loan in self:
            today = fields.Date.context_today(loan)
            if isinstance(loan.return_date, date) and loan.return_date > today:
                raise ValidationError(
                    _("Дата повернення не може бути в майбутньому.")
                )

    @api.constrains("state", "return_date")
    def _check_status_matches_dates(self):
        for loan in self:
            expected_state = "returned" if loan.return_date else "active"
            if loan.state != expected_state:
                raise ValidationError(
                    _("Статус має відповідати датам видачі та повернення.")
                )
