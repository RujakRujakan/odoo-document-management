from odoo import models, fields


class DocumentTransferBoxLine(models.Model):
    _name = "document.transfer.box.line"
    _description = "Document Transfer Box Line"
    _order = "create_date desc"

    sequence = fields.Integer(string="Sequence", default=10)

    transfer_id = fields.Many2one(
        "document.transfer",
        string="Transfer",
        ondelete="cascade",
    )

    box_id = fields.Many2one(
        "document.box",
        string="Box",
        domain="[('warehouse_id', '=', parent.from_warehouse_id)]",
        help="Box to be transferred",
    )

    document_count = fields.Integer(
        string="Documents in Box",
        related="box_id.document_count",
        readonly=True,
        help="Number of documents in this box",
    )

    current_shelf_id = fields.Many2one(
        "document.shelf",
        string="Current Shelf",
        related="box_id.shelf_id",
        readonly=True,
        help="Current shelf of the document",
    )

    destination_shelf_id = fields.Many2one(
        "document.shelf",
        string="Destination Shelf",
        domain="[('warehouse_id', '=', parent.to_warehouse_id)]",
        help="Destination shelf for the document",
    )
