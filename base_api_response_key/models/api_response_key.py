"""Keep the API keys of records, and check them."""

import logging
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import SQL

from odoo.addons.base.models.res_users import API_KEY_SIZE, INDEX_SIZE, KEY_CRYPT_CONTEXT
from odoo.addons.base_api_response.http.caller import check_record

_logger = logging.getLogger(__name__)

LAST_USED_PRECISION = timedelta(hours=1)
"""How much later than the date shown a key can have been used."""


class ApiResponseKey(models.Model):
    """A key that a record uses to call the API.

    The keys are made, hashed and compared like the API keys of Odoo, but they
    are kept apart. Nothing else in Odoo accepts them.
    """

    _name = "api.response.key"
    _description = "API Key of a Record"
    _order = "id desc"

    name = fields.Char("Description", required=True, readonly=True)
    # Not a Reference: the model can disappear when its module is uninstalled.
    res_model = fields.Char("Model", required=True, readonly=True)
    res_id = fields.Many2oneReference("Record ID", model_field="res_model", required=True, readonly=True, index=True)
    caller = fields.Reference(selection="_selection_caller", compute="_compute_caller", string="Record")
    scope = fields.Char(readonly=True, help="A key with a scope opens only the routes that ask for this scope.")
    expiration_date = fields.Datetime(readonly=True)
    last_used = fields.Datetime(readonly=True, help="The key can have been used up to one hour later.")
    # The first characters of the key, to find it. The rest is only known by its hash.
    key_index = fields.Char(required=True, readonly=True, index=True, groups=fields.NO_ACCESS)
    key_hash = fields.Char(required=True, readonly=True, groups=fields.NO_ACCESS)

    @api.model
    def _selection_caller(self):
        """Return the models whose records can have a key.

        :rtype: list[tuple[str, str]]
        """
        return [(model.model, model.name) for model in self.env["ir.model"].sudo().search([("transient", "=", False)])]

    @api.depends("res_model", "res_id")
    def _compute_caller(self):
        """Show nothing for a record that was deleted."""
        for key in self:
            record = key._get_record()
            key.caller = f"{record._name},{record.id}" if record else False

    @api.model
    def _generate(self, record, name, scope=None, expiration_date=None):
        """Create a key for a record.

        Only administrators can, and code that decides so with ``sudo()``.

        :param odoo.models.BaseModel record: the owner, one saved record of any model.
        :param str name: what the key is for.
        :param scope: the ``bearer_scope`` of the routes that the key opens. Without
            it, the key opens every route with ``auth="caller_key"``.
        :type scope: str or None
        :param expiration_date: when the key stops working, in UTC.
        :type expiration_date: datetime.datetime or None
        :return: the key. It is kept nowhere, so this is the only chance to read it.
        :rtype: str
        :raise odoo.exceptions.AccessError: if the user is not an administrator.
        :raise odoo.exceptions.ValidationError: if the date has passed.
        :raise TypeError: if ``record`` is not a record.
        :raise ValueError: if ``record`` is not exactly one saved record.

        Example::

            key = env["api.response.key"].sudo()._generate(device, "Gate 3", scope="gates")
        """
        if not self.env.is_system():
            raise AccessError(self.env._("Only administrators can create API keys for records."))
        check_record(record)
        if expiration_date and expiration_date <= fields.Datetime.now():
            raise ValidationError(self.env._("The expiration date has already passed."))
        key = secrets.token_hex(API_KEY_SIZE)
        created = self.sudo().create(
            {
                "name": name,
                "res_model": record._name,
                "res_id": record.id,
                "scope": (scope or "").strip() or False,
                "expiration_date": expiration_date,
                "key_index": key[:INDEX_SIZE],
                "key_hash": KEY_CRYPT_CONTEXT.hash(key),
            }
        )
        _logger.info("API key %s of %s,%s created by user %s.", created.id, record._name, record.id, self.env.uid)
        return key

    @api.model
    def _keys_of(self, records):
        """Return all keys of some records.

        Example, to sign a contact out everywhere::

            env["api.response.key"].sudo()._keys_of(contact)._revoke()

        :param odoo.models.BaseModel records: records of one model.
        :rtype: ApiResponseKey
        """
        return self.search([("res_model", "=", records._name), ("res_id", "in", records.ids)])

    def _revoke(self):
        """Stop the keys at once and for good."""
        for key in self:
            _logger.info("API key %s of %s,%s revoked by user %s.", key.id, key.res_model, key.res_id, self.env.uid)
        self.unlink()

    def action_revoke(self):
        """Revoke the keys from the screen."""
        self._revoke()

    @api.model
    def _check_key(self, key, scope):
        """Return the stored key that a request carries, if it is valid now.

        :param str key: the key as the client sent it.
        :param scope: the scope that the route asks for.
        :type scope: str or None
        :return: one record, or none if the key is unknown, expired, made for
            another scope, or if its owner is archived or deleted.
        :rtype: ApiResponseKey
        """
        for candidate in self.sudo().search([("key_index", "=", key[:INDEX_SIZE])]):
            if (
                KEY_CRYPT_CONTEXT.verify(key, candidate.key_hash)
                and (not candidate.scope or candidate.scope == scope)
                and (not candidate.expiration_date or candidate.expiration_date > fields.Datetime.now())
                and candidate._owner_is_active()
            ):
                return candidate
        return self.browse()

    def _owner_is_active(self):
        """Tell whether the owner of the key still exists and is not archived.

        :rtype: bool
        """
        record = self._get_record()
        return bool(record) and (not record._active_name or bool(record[record._active_name]))

    def _get_record(self):
        """Return the owner of the key.

        :return: one record with all rights, or ``None`` if it does not exist.
        :rtype: odoo.models.BaseModel or None
        """
        self.ensure_one()
        if self.res_model not in self.env:
            return None
        return self.env[self.res_model].sudo().browse(self.res_id).exists() or None

    def _note_use(self):
        """Remember that the key was used, at most once an hour.

        This has its own short transaction. The date is then also kept when the
        request fails, and a route that only reads stays that way.
        """
        self.ensure_one()
        now = fields.Datetime.now()
        if self.last_used and self.last_used > now - LAST_USED_PRECISION:
            return
        if self.env.registry.in_test_mode() and self.env.cr.readonly:
            # Odoo 18 would refuse the cursor and keep its lock, and the tests would hang.
            return
        update = SQL("UPDATE api_response_key SET last_used = %s WHERE id = %s", now, self.id)
        try:
            with self.env.registry.cursor() as cr:
                cr.execute(update, log_exceptions=False)
        except Exception:
            # Without the date the key is as good as before, so nothing here may refuse a request.
            _logger.debug("The last use of API key %s was not saved.", self.id, exc_info=True)

    @api.autovacuum
    def _gc_useless(self):
        """Delete the keys that can never work again, once a day."""
        useless = self.sudo().search([("expiration_date", "<", fields.Datetime.now())])
        for model, ids in self.sudo()._read_group([], ["res_model"], ["res_id:array_agg"]):
            if model in self.env:
                left = set(self.env[model].sudo().browse(set(ids)).exists().ids)
                useless |= self.sudo()._keys_of(self.env[model].browse(set(ids) - left))
        useless._revoke()
