"""Turn Odoo values into JSON in one predictable way.

==========================  ==================================================
Value                       JSON
==========================  ==================================================
``datetime``                ISO 8601 in UTC, ``"2025-01-31T08:30:00Z"``
``date``, ``time``          ISO 8601, ``"2025-01-31"``, ``"08:30:00"``
``Decimal``, ``UUID``       string
binary field                base64 text
``bytes``                   the ASCII text it holds
empty field                 ``null`` (``false`` only for boolean fields)
many2one field              id or ``null``
one2many, many2many field   list of ids
recordset                   refused, see :func:`serialize`
anything else               refused
==========================  ==================================================
"""

import json
from collections.abc import Mapping
from datetime import date, datetime, time, timezone
from decimal import Decimal
from uuid import UUID

from odoo.exceptions import MissingError
from odoo.models import BaseModel
from odoo.tools import lazy
from odoo.tools.binary import BinaryValue
from odoo.tools.translate import LazyGettext

from .translation import translate


def _datetime_to_iso(value):
    """Format a datetime as ISO 8601 in UTC with a ``Z`` suffix.

    :param datetime.datetime value: naive values are taken as UTC, which is how
        Odoo stores them; aware values are converted.
    :rtype: str
    """
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return f"{value.isoformat()}Z"


def json_default(value):
    """Convert one value that the standard JSON encoder does not know.

    Meant for the ``default`` argument of :func:`json.dumps`.

    :param value: the value to convert.
    :return: a value the encoder can handle.
    :raise TypeError: if there is no single obvious JSON form. Guessing, for
        example with ``str()``, could expose internal details to the client.
    """
    if isinstance(value, BaseModel):
        raise TypeError(
            f"Refusing to serialize the recordset {value._name}: name the fields to expose, "
            f"for example serialize(records, ['id', 'display_name'])."
        )
    if isinstance(value, datetime):
        return _datetime_to_iso(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, BinaryValue):
        return value.to_base64() if value else None
    if isinstance(value, bytes):
        try:
            return value.decode("ascii")
        except UnicodeDecodeError:
            raise TypeError("Refusing to serialize raw bytes: encode them first, for example as base64.") from None
    if isinstance(value, lazy):
        return value._value
    if isinstance(value, LazyGettext):
        return translate(value)
    if isinstance(value, Mapping):
        return dict(value)
    raise TypeError(f"Refusing to serialize an object of type {type(value).__name__}.")


def dumps(value):
    """Encode ``value`` as JSON text.

    :param value: any structure of plain values and values accepted by
        :func:`json_default`.
    :rtype: str
    :raise TypeError: if a value has no predictable JSON form.
    :raise ValueError: for ``NaN`` and infinite numbers, which are not JSON.
    """
    return json.dumps(value, ensure_ascii=False, allow_nan=False, default=json_default)


def serialize(records, fields):
    """Convert records to a list of dictionaries holding only the named fields.

    Values are read with the rights of the environment of ``records``, so access
    rights, record rules and field groups all apply.

    :param records: the recordset to convert.
    :type records: odoo.models.BaseModel
    :param fields: field names. An entry can also be a dictionary that maps a
        relational field to the fields to expose on the other side.
    :type fields: list[str | dict[str, list]]
    :return: one dictionary per record, in the order of ``records``. Take
        ``[0]`` when there is exactly one.
    :rtype: list[dict]
    :raise ValueError: if ``fields`` is empty, or names an unknown field or a
        nested field that is not relational.
    :raise odoo.exceptions.AccessError: if the user may not read a record or a
        field, including on the other side of a nested field.
    :raise odoo.exceptions.MissingError: if a record no longer exists.

    Example::

        serialize(partners, ["id", "name", {"country_id": ["code", "name"]}])
        # [{"id": 7, "name": "Azure", "country_id": {"code": "US", "name": "United States"}}]
    """
    plain, nested = _split_fields(records, fields)
    names = [*plain, *nested]
    rows = records.read(names, load=None)
    if len(rows) != len(records):
        # read() silently drops records deleted in the meantime.
        raise MissingError(records.env._("Record does not exist or has been deleted."))

    result = [{name: _field_value(records._fields[name], row[name]) for name in names} for row in rows]
    for name, subfields in nested.items():
        # Convert the other side once for all the records, not once per record.
        others = records.mapped(name)
        by_id = dict(zip(others.ids, serialize(others, subfields), strict=True))
        for item in result:
            value = item[name]
            item[name] = [by_id[key] for key in value] if isinstance(value, (list, tuple)) else by_id.get(value)
    return result


def _split_fields(records, fields):
    """Validate ``fields`` and separate plain names from nested ones.

    :param records: recordset whose model must have the fields.
    :param fields: see :func:`serialize`.
    :return: the plain names, and a dictionary of nested name to subfields.
    :rtype: tuple[list[str], dict[str, list]]
    :raise ValueError: if ``fields`` is a string, is empty or is not valid.
    """
    if isinstance(fields, str) or not fields:
        raise ValueError(f"Name the fields of {records._name} to expose, as a non-empty list.")
    plain, nested = [], {}
    for entry in fields:
        if isinstance(entry, Mapping):
            nested.update(entry)
        else:
            plain.append(entry)
    for name in [*plain, *nested]:
        if name not in records._fields:
            raise ValueError(f"Unknown field {name!r} on {records._name}.")
    for name in nested:
        if not records._fields[name].relational:
            raise ValueError(f"The field {name!r} on {records._name} is not relational and cannot be nested.")
    return plain, nested


def _field_value(field, value):
    """Return the value to expose for a field.

    ``None`` replaces the ``False`` that Odoo uses for empty fields, and the
    content replaces the dictionary that Odoo returns for binary fields.

    :param odoo.fields.Field field: the field the value comes from.
    :param value: the value returned by ``read()``.
    """
    if value is False and field.type != "boolean":
        return None
    return value["content"] if field.type == "binary" else value
