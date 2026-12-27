import base64
import json
from collections import UserDict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from odoo.exceptions import AccessError, MissingError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.base_api_response import serialize
from odoo.addons.base_api_response.tools.serialization import dumps


@tagged("post_install", "-at_install")
class TestSerialization(TransactionCase):
    """Plain values and records."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Item = cls.env["test.api.response.item"]
        cls.user = new_test_user(cls.env, "sr_user", groups="base.group_user")

    def test_plain_values(self):
        cases = [
            (datetime(2025, 1, 31, 8, 30), "2025-01-31T08:30:00Z"),
            (datetime(2025, 1, 31, 8, 30, tzinfo=timezone(timedelta(hours=2))), "2025-01-31T06:30:00Z"),
            (date(2025, 1, 31), "2025-01-31"),
            (time(8, 30), "08:30:00"),
            (Decimal("1.10"), "1.10"),
            (UUID(int=1), "00000000-0000-0000-0000-000000000001"),
            (b"YWJj", "YWJj"),
            (UserDict(a=1), {"a": 1}),
            ((1, 2), [1, 2]),
            ("عربي", "عربي"),
        ]
        for value, expected in cases:
            self.assertEqual(json.loads(dumps({"value": value}))["value"], expected)

    def test_refused_values(self):
        for value in (self.env.user, self.Item, b"\xff", object(), {1, 2}, timedelta(1), iter([])):
            with self.assertRaises(TypeError):
                dumps({"value": value})
        for value in (float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                dumps(value)

    def test_every_kind_of_field(self):
        content = base64.b64encode(b"\x00\xff")
        tags = self.env["test.api.response.tag"].create([{"name": "A"}, {"name": "B"}])
        item = self.Item.create(
            {
                "name": "Item",
                "price": 1.5,
                "done": True,
                "day": "2025-01-31",
                "moment": "2025-01-31 08:30:00",
                "content": content.decode(),
                "tag_ids": tags.ids,
            }
        )
        child = self.Item.create({"name": "Child", "parent_id": item.id})
        names = ["name", "price", "done", "day", "moment", "content", "parent_id", "child_ids", "tag_ids"]
        rows = json.loads(dumps(serialize(item + child, names)))
        self.assertEqual(
            rows,
            [
                {
                    "name": "Item",
                    "price": 1.5,
                    "done": True,
                    "day": "2025-01-31",
                    "moment": "2025-01-31T08:30:00Z",
                    "content": content.decode(),
                    "parent_id": None,
                    "child_ids": child.ids,
                    "tag_ids": tags.ids,
                },
                {
                    "name": "Child",
                    "price": 0.0,
                    "done": False,
                    "day": None,
                    "moment": None,
                    "content": None,
                    "parent_id": item.id,
                    "child_ids": [],
                    "tag_ids": [],
                },
            ],
        )

    def test_value_of_a_binary_field(self):
        item = self.Item.create({"name": "Item", "content": "AP8="})
        child = self.Item.create({"name": "Child"})
        self.assertEqual(json.loads(dumps([item.content, child.content])), ["AP8=", None])

    def test_nested_fields(self):
        tags = self.env["test.api.response.tag"].create([{"name": "A"}, {"name": "B"}])
        parent = self.Item.create({"name": "Parent"})
        items = self.Item.create(
            [
                {"name": "One", "parent_id": parent.id, "tag_ids": tags.ids},
                {"name": "Two", "tag_ids": tags[1].ids},
            ]
        )
        fields = ["name", {"parent_id": ["name", {"child_ids": ["name"]}], "tag_ids": ["name"]}]
        self.assertEqual(
            serialize(items, fields),
            [
                {
                    "name": "One",
                    "parent_id": {"name": "Parent", "child_ids": [{"name": "One"}]},
                    "tag_ids": [{"name": "A"}, {"name": "B"}],
                },
                {"name": "Two", "parent_id": None, "tag_ids": [{"name": "B"}]},
            ],
        )

    def test_nested_fields_do_not_multiply_queries(self):
        parents = self.Item.create([{"name": f"Parent {number}"} for number in range(20)])
        items = self.Item.create([{"name": "Item", "parent_id": parent.id} for parent in parents])
        fields = ["name", {"parent_id": ["name"]}]

        def queries(records):
            self.env.flush_all()
            self.env.invalidate_all()
            before = self.env.cr.sql_log_count
            serialize(records, fields)
            return self.env.cr.sql_log_count - before

        queries(items)
        self.assertEqual(queries(items), queries(items[:2]))

    def test_fields_must_be_named(self):
        for fields in ([], None, "name", ["nope"], [{"nope": ["id"]}], [{"name": ["id"]}], [{"parent_id": []}]):
            with self.assertRaises(ValueError):
                serialize(self.Item.create({"name": "x"}), fields)

    def test_empty_recordset(self):
        self.assertEqual(serialize(self.Item, ["name", {"tag_ids": ["name"]}]), [])

    def test_access(self):
        company = self.env["res.company"].create({"name": "Other"})
        hidden = self.Item.create({"name": "Hidden", "company_id": company.id})
        visible = self.Item.create({"name": "Visible", "secret": "x"})
        # Values already in the cache must not get around the checks.
        self.assertEqual(serialize(visible, ["secret"]), [{"secret": "x"}])
        with self.assertRaises(AccessError):
            serialize(hidden.with_user(self.user), ["name"])
        with self.assertRaises(AccessError):
            serialize(visible.with_user(self.user), ["name", "secret"])
        visible.parent_id = hidden
        self.env.flush_all()
        with self.assertRaises(AccessError):
            serialize(visible.with_user(self.user), ["name", {"parent_id": ["name"]}])

    def test_deleted_record(self):
        kept, deleted = self.Item.create([{"name": "Kept"}, {"name": "Deleted"}])
        deleted.unlink()
        with self.assertRaises(MissingError):
            serialize(kept + deleted, ["name"])
