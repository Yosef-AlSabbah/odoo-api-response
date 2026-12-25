"""Extend a controller the way another module would."""

from odoo import http

from .main import TestApi


class TestApiOverride(TestApi):
    """Override a route without repeating its options."""

    @http.route()
    def inherited(self):
        return {**super().inherited(), "override": True}
