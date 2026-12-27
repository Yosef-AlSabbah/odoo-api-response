"""API keys that belong to any record: a contact, a vehicle, a device.

A route takes them with ``auth="caller_key"``. Keys are made on the screen
**API Keys of Records**, or from code::

    key = env["api.response.key"].sudo()._generate(device, "Gate 3")
"""

from . import models, wizard
