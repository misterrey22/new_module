from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import _


class LibraryCopy(models.Model):
    _name = "library.copy"
    _description = "Примірник книги"

    # Restrict deletion so removing a book cannot silently delete its copies.
    book_id = fields.Many2one(
        "library.book",
        required=True,
        ondelete="restrict",
        string="Книга",
    )
    inventory_number = fields.Char(string="Інвентарний номер")
    publication_year = fields.Integer(string="Рік публікації")
    condition = fields.Selection(
        [
            ("new", "Новий"),
            ("good", "Добрий"),
            ("damaged", "Пошкоджений"),
        ],
        string="Стан",
        default="good",
        required=True,
    )

    status = fields.Selection(
        [
            ("available", "Доступний"),
            ("issued", "Виданий"),
        ],
        string="Статус",
        compute="_compute_status",
        store=True,
    )
    loan_ids = fields.One2many("library.loan", "copy_id", string="Видачі")

    _rec_name = "inventory_number"

    @api.depends("loan_ids.state")
    def _compute_status(self):
        for copy in self:
            copy.status = (
                "issued"
                if any(loan.state == "active" for loan in copy.loan_ids)
                else "available"
            )

    @api.constrains("publication_year", "book_id")
    def _check_publication_year(self):
        current_year = fields.Date.today().year
        for copy in self:
            year = copy.publication_year
            if year and not 1000 <= year <= current_year:
                raise ValidationError(
                    _("Рік публікації має бути від 1000 до поточного року.")
                )
            if (
                year
                and copy.book_id.publish_year
                and year < copy.book_id.publish_year
            ):
                raise ValidationError(
                    _("Рік публікації примірника не може бути раніше року видання книги.")
                )
