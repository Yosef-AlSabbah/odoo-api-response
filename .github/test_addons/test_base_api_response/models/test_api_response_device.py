"""A kind of caller that is not a user."""

from odoo import fields, models


class TestApiResponseDevice(models.Model):
    """A machine that sends its own key. Real code would store only a hash of it."""

    _name = "test.api.response.device"
    _description = "Test API Response Device"

    name = fields.Char(required=True)
    key = fields.Char(required=True)
    attempts = fields.Integer()
    active = fields.Boolean(default=True)

    _sql_constraints = [("attempts_limit", "CHECK(attempts < 5)", "Too many attempts.")]
