import hmac

from odoo.tests import tagged
from odoo.tools import mute_logger

from .test_key import KeyCase


@tagged("post_install", "-at_install")
class TestCallersExample(KeyCase):
    """The example of the README does what the README says."""

    def bearer(self, record):
        """Return the header with a new key of a record."""
        return {"Authorization": f"Bearer {self.Key._generate(record, 'x')}"}

    def test_user(self):
        key = self.env["res.users.apikeys"].with_user(self.user).sudo()._generate(None, "x", None)
        response = self.call("GET", "/api/me", headers={"X-API-Key": key})
        self.assertSuccess(response, {"id": self.user.id, "name": self.user.name})

    def test_contact(self):
        other = self.contact.create({"name": "Other"})
        address, _hidden = self.contact.create(
            [
                {"name": "Home", "city": "Gaza", "parent_id": self.contact.id},
                {"name": "Hidden", "city": "Gaza", "parent_id": other.id},
            ]
        )
        response = self.call("GET", "/api/addresses", headers=self.bearer(self.contact))
        self.assertEqual(response.json()["data"], [{"id": address.id, "name": "Home", "city": "Gaza"}])

    @mute_logger("odoo.http")
    def test_device(self):
        first, second = self.env["my.device"].create([{"name": "A"}, {"name": "B"}])
        response = self.call("POST", "/api/temperature", json={"celsius": 21.5}, headers=self.bearer(first))
        self.assertSuccess(response, {})
        (first + second).invalidate_recordset()
        self.assertEqual((first.celsius, second.celsius), (21.5, 0))
        response = self.call("POST", "/api/temperature", json={"celsius": 1}, headers=self.bearer(self.contact))
        self.assertEqual(response.status_code, 403)

    @mute_logger("odoo.http")
    def test_webhook(self):
        def send(secret):
            signature = hmac.new(secret, b'{"number": 7}', "sha256").hexdigest()
            headers = {"Content-Type": "application/json", "X-Shop-Signature": signature}
            return self.call("POST", "/api/shop/orders", data=b'{"number": 7}', headers=headers)

        self.assertEqual(send(b"").status_code, 401)
        self.env["ir.config_parameter"].sudo().set_param("my_module.shop_secret", "s3cret")
        self.assertSuccess(send(b"s3cret"), {"number": 7, "from": self.env.ref("base.main_partner").name})
        self.assertEqual(send(b"wrong").status_code, 401)
