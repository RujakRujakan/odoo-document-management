import base64
from io import BytesIO
import qrcode
from odoo import models, fields, api


class DocumentShelf(models.Model):
    _name = "document.shelf"
    _description = "Document Storage Shelf"
    _order = "create_date desc"

    name = fields.Char(
        string="Shelf Name",
        required=True,
        help="Name or identifier of the shelf",
    )

    code = fields.Char(
        string="Shelf Code",
        required=True,
        help="Unique code for the shelf",
    )

    warehouse_id = fields.Many2one(
        "document.warehouse",
        string="Warehouse",
        required=True,
        ondelete="cascade",
        help="Warehouse where this shelf is placed",
    )

    description = fields.Text(
        string="Description",
        help="Description of the shelf",
    )

    capacity = fields.Integer(
        string="Box Capacity",
        default=10,
        help="Maximum number of boxes this shelf can hold",
    )

    box_ids = fields.One2many(
        "document.box",
        "shelf_id",
        string="Boxes",
        help="Boxes on this shelf",
    )

    box_count = fields.Integer(
        string="Box Count",
        compute="_compute_box_count",
        help="Number of boxes on this shelf",
    )

    document_count = fields.Integer(
        string="Document Count",
        compute="_compute_document_count",
        help="Total number of documents on this shelf",
    )

    qr_code = fields.Binary(
        string="QR Code",
        compute="_compute_qr_code",
        help="Scan untuk lihat daftar box di rak ini"
    )

    capacity_usage = fields.Float(
        string="Capacity Usage (%)",
        compute="_compute_capacity_usage",
        store=False,
        help="Persentase penggunaan kapasitas rak berdasarkan jumlah box"
    )

    avg_docs_per_box = fields.Float(
        string="Average Documents per Box",
        compute="_compute_avg_docs_per_box",
        store=False,
        help="Rata-rata jumlah dokumen per box di rak ini"
    )

    _sql_constraints = [
        ("code_unique", "UNIQUE(code)", "Shelf code must be unique!"),
    ]

    @api.onchange("box_ids")
    def _onchange_box_ids_qr(self):
        for shelf in self:
            shelf._compute_qr_code()

    @api.depends(
        "code",
        "box_ids",
        "box_ids.name",
        "box_ids.document_count",
        "box_ids.document_ids",
        "box_ids.document_ids.available_quantity"
    )
    def _compute_qr_code(self):
        for shelf in self:
            if not shelf.code:
                shelf.qr_code = False
                continue

            box_list = ""
            if shelf.box_ids:
                box_list = "\n".join(["- %s" % (box.name or "Tanpa Nama") for box in shelf.box_ids])
            else:
                box_list = "(Rak kosong, tidak ada box)"

            qr_text = "Rak: %s\nBox:\n%s" % (shelf.code, box_list)

            qr = qrcode.QRCode(
                version=None,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=8,
                border=4,
            )
            qr.add_data(qr_text)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = BytesIO()
            img.save(buffer, format="PNG")
            shelf.qr_code = base64.b64encode(buffer.getvalue())

    @api.depends("box_count", "capacity")
    def _compute_capacity_usage(self):
        for shelf in self:
            if shelf.capacity > 0:
                shelf.capacity_usage = (shelf.box_count / shelf.capacity) * 100.0
            else:
                shelf.capacity_usage = 0.0

    @api.depends("document_count", "box_count")
    def _compute_avg_docs_per_box(self):
        for shelf in self:
            if shelf.box_count > 0:
                shelf.avg_docs_per_box = shelf.document_count / shelf.box_count
            else:
                shelf.avg_docs_per_box = 0.0

    @api.depends("box_ids")
    def _compute_box_count(self):
        for shelf in self:
            shelf.box_count = len(shelf.box_ids)

    @api.depends("box_ids", "box_ids.document_count")
    def _compute_document_count(self):
        for shelf in self:
            shelf.document_count = sum(box.document_count for box in shelf.box_ids)

    def name_get(self):
        result = []
        for shelf in self:
            name = f"[{shelf.warehouse_id.code}] {shelf.name} ({shelf.code})"
            result.append((shelf.id, name))
        return result

    @api.model
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        args = args or []
        if name:
            shelves = self.search(
                [
                    "|",
                    "|",
                    ("name", operator, name),
                    ("code", operator, name),
                    ("warehouse_id.name", operator, name),
                ]
                + args,
                limit=limit,
            )
        else:
            shelves = self.search(args, limit=limit)
        return shelves.name_get()

    def action_view_boxes(self):
        """View all boxes on this shelf"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Boxes on Shelf",
            "res_model": "document.box",
            "view_mode": "list,form",
            "domain": [("shelf_id", "=", self.id)],
            "context": {"default_shelf_id": self.id},
        }

    def action_view_documents(self):
        """View all documents on this shelf"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Documents on Shelf",
            "res_model": "document.document",
            "view_mode": "list,form",
            "domain": [("box_id.shelf_id", "=", self.id), ("state", "=", "available")],
            "context": {"default_box_id": False, "default_shelf_id": self.id},
        }

    def action_download_qr_code(self):
        """Download the QR code as a PNG file"""
        self.ensure_one()
        if not self.qr_code:
            raise ValidationError(_("QR Code not available for this document"))
        
        filename = f"QR_{self.code}_{self.name}.png"
        # Clean filename from special characters
        filename = "".join(c for c in filename if c.isalnum() or c in (' ', '-', '_', '.')).rstrip()
        
        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/document.shelf/{self.id}/qr_code/{filename}?download=true',
            'target': 'self',
        }
