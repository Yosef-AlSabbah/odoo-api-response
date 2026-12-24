"""Models with one field of every kind that matters to the serializer."""

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class TestStandardizedTag(models.Model):
    """The other side of a many2many field."""

    _name = "test.standardized.tag"
    _description = "Test Standardized Tag"

    name = fields.Char(required=True)


class TestStandardizedItem(models.Model):
    """A record that belongs to a company and has a field for administrators."""

    _name = "test.standardized.item"
    _description = "Test Standardized Item"
    _order = "sequence"

    name = fields.Char(required=True)
    code = fields.Char()
    label = fields.Char(translate=True)
    sequence = fields.Integer()
    price = fields.Float()
    done = fields.Boolean()
    day = fields.Date()
    moment = fields.Datetime()
    content = fields.Binary()
    secret = fields.Char(groups="base.group_system")
    company_id = fields.Many2one("res.company")
    parent_id = fields.Many2one("test.standardized.item", ondelete="restrict")
    child_ids = fields.One2many("test.standardized.item", "parent_id")
    tag_ids = fields.Many2many("test.standardized.tag")

    _sql_constraints = [("code_unique", "UNIQUE(code)", "The code must be unique.")]

    @api.constrains("price")
    def _check_price(self):
        """Refuse negative prices, to have a validation error to test.

        :raise odoo.exceptions.ValidationError: if a price is negative.
        """
        for item in self:
            if item.price < 0:
                raise ValidationError(self.env._("The price cannot be negative."))
