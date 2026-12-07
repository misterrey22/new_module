from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import _


class LibraryBook(models.Model):
    _name = "library.book"
    _description = "Книга бібліотеки"
    _rec_name = "name"

    name = fields.Char(string="Назва", required=True)
    author = fields.Char(string="Автор")
    isbn = fields.Char(string="ISBN")
    publish_year = fields.Integer(string="Рік видання")
    image_1920 = fields.Image(
        string="Обкладинка",
        max_width=512,
        max_height=512,
    )
    copy_ids = fields.One2many("library.copy", "book_id", string="Примірники")
    copy_count = fields.Integer(
        string="Усього примірників",
        compute="_compute_copy_counts",
        store=True,
    )
    available_copy_count = fields.Integer(
        string="Доступні примірники",
        compute="_compute_copy_counts",
        store=True,
    )
    issued_copy_count = fields.Integer(
        string="Видані примірники",
        compute="_compute_copy_counts",
        store=True,
    )

    @api.depends("copy_ids", "copy_ids.status")
    def _compute_copy_counts(self):
        for book in self:
            book.copy_count = len(book.copy_ids)
            book.available_copy_count = len(
                book.copy_ids.filtered(lambda copy: copy.status == "available")
            )
            book.issued_copy_count = book.copy_count - book.available_copy_count

    @api.constrains("publish_year")
    def _check_publish_year(self):
        current_year = fields.Date.today().year
        for book in self:
            if book.publish_year and not 1000 <= book.publish_year <= current_year:
                raise ValidationError(
                    _("Рік видання має бути від 1000 до поточного року.")
                )
            if book.publish_year and any(
                copy.publication_year < book.publish_year
                for copy in book.copy_ids
                if copy.publication_year
            ):
                raise ValidationError(
                    _("Рік видання книги не може бути пізніше за рік публікації примірника.")
                )
