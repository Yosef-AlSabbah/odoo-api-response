from unittest import skipUnless
from unittest.mock import patch

from odoo import exceptions
from odoo.tests import tagged
from odoo.tools import mute_logger

from ..controllers.main import CALLS
from .common import ApiCase

DISPATCHER_LOGGER = "odoo.addons.base_api_response.http.dispatcher"


@tagged("post_install", "-at_install")
class TestDatabase(ApiCase):
    """Commit, rollback and retry."""

    def setUp(self):
        super().setUp()
        self.login()

    def count(self, name):
        """Count the items with a name, as the database has them."""
        return self.Item.search_count([("name", "=", name)])

    def test_success_is_kept(self):
        response = self.call("POST", "/test_api/items", json={"name": "Kept"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.count("Kept"), 1)

    @mute_logger("odoo.http", DISPATCHER_LOGGER)
    def test_failure_is_rolled_back(self):
        """Whether the controller raises or returns the error."""
        failures = {
            "return": 400,
            "return_plain": 409,
            "serialize": 500,
            "api": 409,
            "user": 422,
            "not_found": 404,
            "unexpected": 500,
        }
        for fail, status in failures.items():
            with self.subTest(fail):
                response = self.call("POST", "/test_api/items", json={"name": "Dropped", "fail": fail})
                self.assertEqual(response.status_code, status, response.text)
                self.assertEqual(self.count("Dropped"), 0)

    @mute_logger("odoo.http", "odoo.sql_db", "odoo.service.model")
    def test_serialization_failure_is_retried(self):
        with patch("odoo.service.model.time.sleep"):
            response = self.call("POST", "/test_api/retry", json={"name": "Retried", "failures": 2})
        self.assertSuccess(response, 3)
        self.assertEqual(self.count("Retried"), 1)

    @mute_logger("odoo.http", "odoo.sql_db", "odoo.service.model", DISPATCHER_LOGGER)
    def test_retries_are_exhausted(self):
        with patch("odoo.service.model.time.sleep"):
            response = self.call("POST", "/test_api/retry", json={"name": "Lost", "failures": 99})
        self.assertError(response, 503, "Service temporarily unavailable, please try again")
        self.assertEqual(len(CALLS), 5)
        self.assertEqual(self.count("Lost"), 0)

    @skipUnless(hasattr(exceptions, "ConcurrencyError"), "Odoo 18 does not have this exception")
    @mute_logger("odoo.http", "odoo.service.model", DISPATCHER_LOGGER)
    def test_concurrency_error(self):
        """The exception with which Odoo code itself asks for a retry."""
        with patch("odoo.service.model.time.sleep"):
            response = self.call("POST", "/test_api/retry", json={"name": "Lost", "failures": 99, "odoo_error": True})
        self.assertError(response, 503, "Service temporarily unavailable, please try again")
        self.assertEqual(len(CALLS), 5)
        self.assertEqual(self.count("Lost"), 0)

    @mute_logger("odoo.http", "odoo.sql_db")
    def test_write_in_readonly_route(self):
        """Odoo runs the route again with a cursor that can write."""
        response = self.call("GET", "/test_api/readonly?name=Written")
        self.assertSuccess(response, 2)
        self.assertEqual(self.count("Written"), 1)
