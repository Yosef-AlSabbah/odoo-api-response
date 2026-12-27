"""Remember which requests were already carried out, and their answers."""

from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import SQL

from ..tools.settings import IDEMPOTENCY_MAX_AGE, get_positive_int

DEFAULT_MAX_AGE = 24 * 60 * 60
LONGEST_AGE = 10 * 365 * DEFAULT_MAX_AGE


class ApiResponseIdempotency(models.Model):
    """One request that carried an idempotency key.

    A row is written in the transaction of the request itself. It therefore
    exists exactly when the changes of that request do. Only the code of this
    module reads it, because it holds answers that were meant for one user.
    """

    _name = "api.response.idempotency"
    _description = "API Request with an Idempotency Key"
    _log_access = False

    # Hash of the user and the key.
    digest = fields.Char(required=True)
    # Hash of the request, to notice a key that is used for another one.
    fingerprint = fields.Char(required=True)
    date = fields.Datetime(required=True, index=True)
    # The answer as JSON. Empty when it cannot be repeated.
    response = fields.Text()

    _sql_constraints = [("digest_unique", "UNIQUE(digest)", "The key is already used.")]

    @api.model
    def _try_lock(self, digest):
        """Reserve a key until the end of the transaction, without waiting.

        :param str digest: the hash of the user and the key.
        :return: ``False`` if another request that is still running has it.
        :rtype: bool
        """
        number = int.from_bytes(bytes.fromhex(digest)[:8], "big", signed=True)
        self.env.cr.execute(SQL("SELECT pg_try_advisory_xact_lock(%s)", number))
        return self.env.cr.fetchone()[0]

    @api.model
    def _find(self, digest):
        """Return the request that used a key, unless that was too long ago.

        :param str digest: the hash of the user and the key.
        :return: one record or none.
        :rtype: ApiResponseIdempotency
        """
        known = self.search([("digest", "=", digest)])
        if known and known.date < self._oldest_date():
            known.unlink()
            return self.browse()
        return known

    @api.model
    def _remember(self, digest, fingerprint):
        """Write down that a request with this key is carried out now.

        :param str digest: the hash of the user and the key.
        :param str fingerprint: the hash of the request.
        :rtype: ApiResponseIdempotency
        :raise psycopg2.errors.SerializationFailure: if another request finished
            with the key after this transaction began. Odoo then runs this
            request again, and it finds the answer of the other one.
        """
        # create() would raise a UniqueViolation instead, which Odoo does not retry.
        self.env.cr.execute(
            SQL(
                """INSERT INTO api_response_idempotency (digest, fingerprint, date)
                   VALUES (%s, %s, %s) ON CONFLICT (digest) DO NOTHING RETURNING id""",
                digest,
                fingerprint,
                fields.Datetime.now(),
            )
        )
        return self.browse(self.env.cr.fetchone()[0])

    @api.model
    def _oldest_date(self):
        """Return the date before which a key is forgotten.

        :rtype: datetime.datetime
        """
        max_age = get_positive_int(IDEMPOTENCY_MAX_AGE, DEFAULT_MAX_AGE, self.env)
        return fields.Datetime.now() - timedelta(seconds=min(max_age, LONGEST_AGE))

    @api.autovacuum
    def _gc_expired(self):
        """Delete the keys that are forgotten, once a day."""
        self.env.cr.execute(SQL("DELETE FROM api_response_idempotency WHERE date < %s", self._oldest_date()))
