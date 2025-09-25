import base64
from io import BytesIO

import qrcode

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class DocumentBoxPosition(models.Model):
    """Model to track specific positions of documents within a box"""

    _name = "document.box.position"
    _description = "Document Position in Box"
    _order = "position_number"

    box_id = fields.Many2one(
        "document.box", string="Box", required=True, ondelete="cascade"
    )

    document_id = fields.Many2one(
        "document.document", string="Document", required=True, ondelete="cascade"
    )

    position_number = fields.Integer(
        string="Position",
        required=True,
        help="Position number within the box (1 = front)",
    )

    position_notes = fields.Text(
        string="Position Notes", help="Additional notes about document position"
    )

    _sql_constraints = [
        (
            "unique_position",
            "UNIQUE(box_id, position_number)",
            "Position number must be unique within a box!",
        ),
        (
            "unique_document_position",
            "UNIQUE(box_id, document_id)",
            "Document can only have one position in a box!",
        ),
    ]
