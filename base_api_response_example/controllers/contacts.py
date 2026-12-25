"""List, read and create contacts. This is the example of the README."""

from odoo import http
from odoo.http import request

from odoo.addons.base_api_response import ApiError, StandardResponse, api_route, paginate, serialize

CONTACT_FIELDS = ["id", "name", "email", {"country_id": ["code", "name"]}]


class ContactApi(http.Controller):
    """Contacts, with the rights of the user who owns the API key."""

    @api_route("/api/contacts", auth="bearer", bearer_scope="rpc", methods=["GET"], readonly=True)
    def list_contacts(self):
        """Return one page of contacts: ``?page=2&page_size=20``."""
        return paginate(request.env["res.partner"], [], CONTACT_FIELDS)

    @api_route("/api/contacts/<int:contact_id>", auth="bearer", bearer_scope="rpc", methods=["GET"], readonly=True)
    def get_contact(self, contact_id):
        """Return one contact.

        Searching, unlike browsing, gives the same answer for a contact that
        does not exist and for one the user may not see.
        """
        contact = request.env["res.partner"].search([("id", "=", contact_id)])
        if not contact:
            raise ApiError("Contact not found", status_code=404)
        return serialize(contact, CONTACT_FIELDS)[0]

    @api_route("/api/contacts", auth="bearer", bearer_scope="rpc", methods=["POST"])
    def create_contact(self, name, email=None):
        """Create a contact from a JSON body such as ``{"name": "Azure"}``."""
        if email and "@" not in email:
            raise ApiError("Validation failed", errors={"email": ["Enter a valid e-mail address."]})
        contact = request.env["res.partner"].create({"name": name, "email": email})
        return StandardResponse.success(serialize(contact, CONTACT_FIELDS)[0], "Contact created", status_code=201)
