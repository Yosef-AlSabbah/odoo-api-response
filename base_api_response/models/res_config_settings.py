"""Show the options of this module in the settings of Odoo."""

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from ..tools import settings

# The names of the numbers on the screen, with their system parameters and defaults.
NUMBERS = {
    "api_response_page_size": (settings.PAGE_SIZE, settings.DEFAULT_PAGE_SIZE),
    "api_response_max_page_size": (settings.MAX_PAGE_SIZE, settings.DEFAULT_MAX_PAGE_SIZE),
    "api_response_signature_max_age": (settings.SIGNATURE_MAX_AGE, settings.DEFAULT_SIGNATURE_MAX_AGE),
    "api_response_idempotency_hours": (settings.IDEMPOTENCY_HOURS, settings.DEFAULT_IDEMPOTENCY_HOURS),
}
LARGEST_NUMBER = 2**31 - 1


class ResConfigSettings(models.TransientModel):
    """The section **API** of the settings. Every option is a system parameter."""

    _inherit = "res.config.settings"

    api_response_page_size = fields.Integer("Items per page", config_parameter=settings.PAGE_SIZE)
    api_response_max_page_size = fields.Integer("Maximum items per page", config_parameter=settings.MAX_PAGE_SIZE)
    api_response_error_codes = fields.Boolean("Error codes", config_parameter=settings.ERROR_CODES)
    api_response_signature_max_age = fields.Integer(
        "Maximum age of a signature", config_parameter=settings.SIGNATURE_MAX_AGE
    )
    api_response_idempotency_required = fields.Boolean(
        "Require idempotency keys", config_parameter=settings.IDEMPOTENCY_REQUIRED
    )
    api_response_idempotency_hours = fields.Integer(
        "Keep idempotency keys", config_parameter=settings.IDEMPOTENCY_HOURS
    )

    api_response_callers = fields.Char("Accepted callers", config_parameter=settings.CALLERS)

    @api.constrains(*NUMBERS)
    def _check_api_response_numbers(self):
        """Refuse numbers that the routes would ignore.

        :raise odoo.exceptions.ValidationError: if one is not greater than zero.
        """
        for record in self:
            for name in NUMBERS:
                if record[name] <= 0:
                    label = record.fields_get([name], ["string"])[name]["string"]
                    raise ValidationError(self.env._("%s: enter a whole number greater than zero.", label))

    @api.constrains("api_response_callers")
    def _check_api_response_callers(self):
        """Refuse a name that would lock everyone out.

        :raise odoo.exceptions.ValidationError: if a model does not exist.
        """
        for record in self:
            for name in settings.split_names(record.api_response_callers):
                if name not in self.env:
                    raise ValidationError(self.env._("There is no model with the name %s.", name))

    @api.model
    def get_values(self):
        """Show the numbers that the routes really use.

        A system parameter that is missing or not valid has no effect. Showing it
        as zero would also keep people from saving any other setting.
        """
        values = super().get_values()
        for name, (key, default) in NUMBERS.items():
            values[name] = min(settings.get_positive_int(key, default, self.env), LARGEST_NUMBER)
        return values
