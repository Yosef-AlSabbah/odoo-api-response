"""The device of the example in the README."""

from odoo import fields, models


class MyDevice(models.Model):
    """A thermometer that calls the API."""

    _name = "my.device"
    _description = "My Device"

    name = fields.Char(required=True)
    celsius = fields.Float()
