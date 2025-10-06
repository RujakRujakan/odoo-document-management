import base64
from io import BytesIO

import qrcode

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class Document(models.Model):
    _name = "document.document"
    _description = "Document"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc"

    name = fields.Char(
        string="Name",
        required=True,
        tracking=True,
        help="Name or title of the document",
    )

    code = fields.Char(
        string="Code",
        required=True,
        copy=False,
        readonly=True,
        tracking=True,
        default=lambda self: _("New"),
        help="Unique identifier for the document",
    )

    description = fields.Text(
        string="Description", help="Detailed description of the document"
    )

    document_type = fields.Selection(
        [
            ("legal", "Legal Document"),
            ("employment_agreement", "Employment Agreement"),
            ("business_contract", "Business Contract"),
            ("financial_report", "Financial Report"),
            ("meeting_minutes", "Meeting Minutes"),
            ("degree_letter", "Decree Letter"),
            ("other", "Other"),
        ],
        string="Type",
        required=True,
        default="other",
        tracking=True,
    )

    # Enhanced warehouse hierarchy
    current_warehouse_id = fields.Many2one(
        "document.warehouse",
        string="Warehouse",
        tracking=True,
        default=lambda self: self._get_default_warehouse(),
        help="Current storage warehouse of the document",
    )

    shelf_id = fields.Many2one(
        "document.shelf",
        string="Shelf",
        tracking=True,
        domain=[("warehouse_id", "=", current_warehouse_id)],
        help="Shelf where the document is stored",
    )

    box_id = fields.Many2one(
        "document.box",
        string="Box",
        tracking=True,
        domain=[("shelf_id", "=", shelf_id)],
        help="Box where the document is stored",
    )

    # Quantity management
    destroyed_quantity = fields.Integer(
        string="Destroyed Quantity",
        default=0,
        tracking=True,
        help="Number of copies that have been destroyed",
    )

    destruction_line_ids = fields.One2many(
        "document.destruction.line",
        "document_id",
        string="Destruction Lines",
        help="All destruction records for this document",
    )

    last_destruction_date = fields.Date(
        string="Last Destruction Date",
        compute="_compute_last_destruction_date",
        store=True,
        help="Date of the most recent destruction",
    )

    quantity = fields.Integer(
        string="Quantity",
        default=1,
        required=True,
        tracking=True,
        help="Number of copies of this document",
    )

    available_quantity = fields.Integer(
        string="Available Quantity",
        compute="_compute_available_quantity",
        store=True,
        help="Number of copies available for borrowing",
    )

    borrowed_quantity = fields.Integer(
        string="Borrowed Quantity",
        compute="_compute_borrowed_quantity",
        store=True,
        help="Number of copies currently borrowed",
    )

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("available", "Available"),
            ("partially_borrowed", "Partially Borrowed"),
            ("fully_borrowed", "Fully Borrowed"),
            ("returned", "Returned"),
            ("rejected", "Rejected"), 
        ],
        string="State",
        default="draft",
        tracking=True,
        compute="_compute_state",
        store=True,
        help="Current state of the document",
    )

    created_date = fields.Date(
        string="Created Date",
        default=fields.Date.context_today,
        required=True,
        help="Date when document was created/registered",
    )

    customer_id = fields.Many2one(
        "res.partner",
        domain=[("is_company", "=", True)],
        string="Customer",
        default=lambda self: self.env.user.partner_id.parent_id.id,
        required=True,
        tracking=True,
        help="Customer of the document",
    )

    # Borrowing related fields
    borrowing_line_ids = fields.One2many(
        "document.borrowing.line",
        "document_id",
        string="Borrowing Lines",
        help="All borrowing‐line entries for this document",
    )

    current_borrowing_line_ids = fields.One2many(
        "document.borrowing.line",
        "document_id",
        string="Current Borrowing Lines",
        compute="_compute_current_borrowing_lines",
        help="Borrowing lines not yet fully returned",
    )

    is_overdue = fields.Boolean(
        string="Is Overdue",
        compute="_compute_is_overdue",
        store=True,
        help="Whether any copy of the document is overdue for return",
    )

    transfer_line_ids = fields.One2many(
        "document.transfer.line",
        "document_id",
        string="Transfer Lines",
        help="Transfer lines for this document",
    )

    is_transfer = fields.Boolean(
        string="In Transfer",
        compute="_compute_is_transfer",
        store=True,
        help="Whether the document is currently being transferred",
    )

    qr_code = fields.Binary(
        string="QR Code",
        compute="_compute_qr_code",
        help="QR Code for the document",
    )

    user_state = fields.Selection(
        [("draft", "Draft"), ("send", "Send")],
        string="Status",
        default="draft",
        tracking=True,
        help="User-level status: draft = user still editing (hidden from admin), send = user submitted (visible to admin)",
    )

    combined_state = fields.Selection([
        ('draft', 'Draft'),
        ('send', 'Send'),
        ("available", "Available"),
        ("partially_borrowed", "Partially Borrowed"),
        ("fully_borrowed", "Fully Borrowed"),
        ("returned", "Returned"),
        ("rejected", "Rejected"), 
    ], string="State", compute="_compute_combined_state", store=True)

    is_return_requested = fields.Boolean(
        string="Return Requested",
        default=False,
        tracking=True,
        help="Set to true when user requests a return"
    )

    admin_message = fields.Text(string="Admin Message")

    can_request_return = fields.Boolean(
        string="Can Request Return", compute="_compute_can_request_return"
    )

    _sql_constraints = [
        ("code_unique", "UNIQUE(code)", "Document code must be unique!"),
        (
            "quantity_positive",
            "CHECK(quantity > 0)",
            "Quantity must be greater than 0!",
        ),
    ]

    @api.model
    def _get_default_warehouse(self):
        """Get the default warehouse from configuration"""
        central_warehouse_id = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("document.central_warehouse_id", default=False)
        )
        if central_warehouse_id:
            warehouse = self.env["document.warehouse"].browse(int(central_warehouse_id))
            if warehouse.exists():
                return warehouse.id
        return False

    def action_request_return(self):
        """Dipanggil user untuk minta return document"""
        for rec in self:
            rec.is_return_requested = True
            rec.message_post(body=_("User has requested to return this document."))
    
    def action_cancel_request_return(self):
        """Opsional: biar user bisa batalkan request"""
        for rec in self:
            rec.is_return_requested = False
            rec.message_post(body=_("User has canceled the return request."))

    @api.depends("state", "is_return_requested", "is_transfer")
    def _compute_can_request_return(self):
        for rec in self:
            rec.can_request_return = (
                rec.state == "available"
                and not rec.is_return_requested
                and not rec.is_transfer
            )

    @api.depends('user_state', 'state', 'create_uid')
    def _compute_combined_state(self):
        for rec in self:
            if not rec.create_uid or not rec.create_uid.id:
                # record baru dibuat di form, belum ada create_uid → ikuti user_state dulu
                if rec.user_state == 'draft':
                    rec.combined_state = 'draft'
                elif rec.user_state == 'send':
                    rec.combined_state = 'send' if rec.state == 'draft' else rec.state
                else:
                    rec.combined_state = False
                continue
    
            # kalau dokumen dibuat oleh admin (bukan customer) → langsung pakai state
            if not rec.create_uid.has_group('document_management_system.group_customer'):
                rec.combined_state = rec.state
            else:
                # dokumen dibuat oleh user (customer)
                if rec.user_state == 'draft':
                    rec.combined_state = 'draft'
                elif rec.user_state == 'send':
                    rec.combined_state = 'send' if rec.state == 'draft' else rec.state
                else:
                    rec.combined_state = False

    @api.model
    def create(self, vals):
        if vals.get("code", _("New")) == _("New"):
            vals["code"] = self.env["ir.sequence"].next_by_code(
                "document.document"
            ) or _("New")

        # Set default warehouse if not provided
        if not vals.get("current_warehouse_id"):
            default_warehouse = self._get_default_warehouse()
            if default_warehouse:
                vals["current_warehouse_id"] = default_warehouse

        if "user_state" not in vals:
            vals["user_state"] = "draft"

        return super(Document, self).create(vals)

    def action_user_send(self):
        """Called by customer (user) to submit document for admin review/viewing"""
        for rec in self:
            rec.user_state = "send"
            # optional: add chatter note
            rec.message_post(body=_("Document submitted by user (Send)"))

    def action_user_set_draft(self):
        """Allow user to revert document back to draft (if needed)"""
        for rec in self:
            rec.user_state = "draft"
            rec.message_post(body=_("Document reverted to Draft by user"))

    @api.depends(
        "borrowing_line_ids",
        "borrowing_line_ids.state",
        "borrowing_line_ids.remaining_quantity",
    )
    def _compute_borrowed_quantity(self):
        for document in self:
            # Count up remaining_quantity of all borrowed/partially_returned lines
            active_lines = document.borrowing_line_ids.filtered(
                lambda l: l.state in ("borrowed", "partially_returned", "overdue")
            )
            document.borrowed_quantity = sum(active_lines.mapped("remaining_quantity"))

    @api.depends("quantity", "borrowed_quantity", "destroyed_quantity")
    def _compute_available_quantity(self):
        for document in self:
            # Exclude borrowed, lost, damaged, and destroyed copies
            total_unavailable = document.borrowed_quantity + document.destroyed_quantity
            document.available_quantity = max(0, document.quantity - total_unavailable)

    @api.depends(
        "destruction_line_ids", "destruction_line_ids.destruction_id.destruction_date"
    )
    def _compute_last_destruction_date(self):
        for document in self:
            completed_destructions = document.destruction_line_ids.filtered(
                lambda l: l.destruction_id.state == "done"
            )
            if completed_destructions:
                document.last_destruction_date = max(
                    completed_destructions.mapped("destruction_id.destruction_date")
                )
            else:
                document.last_destruction_date = False

    @api.depends(
        "available_quantity",
        "quantity",
        "borrowed_quantity",
        "destroyed_quantity",
        "borrowing_line_ids.state",
    )
    def _compute_state(self):
        for document in self:
            # Calculate total unavailable quantity (borrowed + destroyed)
            total_unavailable = document.borrowed_quantity + document.destroyed_quantity

            # Calculate available quantity
            available_qty = max(0, document.quantity - total_unavailable)

            # Check if document is in draft and should remain so
            if not hasattr(document, "_origin") or not document._origin:
                # New record, keep draft state initially
                if not document.state or document.state == "draft":
                    continue

            # Determine state based on availability and borrowing state
            if available_qty == 0 and document.borrowed_quantity > 0:
                document.state = "fully_borrowed"
            elif available_qty > 0 and document.borrowed_quantity > 0:
                document.state = "partially_borrowed"
            elif document.borrowed_quantity == 0 and available_qty > 0:
                # Only set to available if there are no active borrowings
                active_borrowings = document.borrowing_line_ids.filtered(
                    lambda line: line.state
                    in ("borrowed", "partially_returned", "overdue")
                )
                if not active_borrowings:
                    # Don't auto-change from draft to available
                    if document.state != "draft":
                        document.state = "available"
                else:
                    # This handles edge cases where borrowed_quantity might be 0
                    # but there are still active borrowing lines
                    document.state = "partially_borrowed"
            elif available_qty == document.quantity:
                # All copies are available (no borrowings, losses, damages, or destructions)
                # Don't auto-change from draft to available
                if document.state != "draft":
                    document.state = "available"

    @api.depends("borrowing_line_ids.remaining_quantity")
    def _compute_current_borrowing_lines(self):
        for document in self:
            # lines with remaining_quantity > 0 are still "current"
            document.current_borrowing_line_ids = document.borrowing_line_ids.filtered(
                lambda line: line.remaining_quantity > 0
            )

    @api.depends(
        "current_borrowing_line_ids",
        "current_borrowing_line_ids.borrowing_id.return_date",
    )
    def _compute_is_overdue(self):
        today = fields.Date.context_today(self)
        for document in self:
            # find any line whose parent borrowing has a past return_date
            overdue_lines = document.current_borrowing_line_ids.filtered(
                lambda line: (
                    line.borrowing_id.return_date
                    and line.borrowing_id.return_date < today
                )
            )
            document.is_overdue = bool(overdue_lines)

    @api.depends("transfer_line_ids", "transfer_line_ids.transfer_id.state")
    def _compute_is_transfer(self):
        for document in self:
            active_transfers = document.transfer_line_ids.filtered(
                lambda t: t.transfer_id.state == "in_progress"
            )
            document.is_transfer = bool(active_transfers)

    def _compute_qr_code(self):
        for document in self:
            if not document.code:
                continue

            qr = qrcode.QRCode(
                version=None,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=8,
                border=4,
            )
            qr.add_data(document.code)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = BytesIO()
            img.save(buffer, format="PNG")
            qr_image = base64.b64encode(buffer.getvalue())
            document.qr_code = qr_image

    @api.onchange("current_warehouse_id")
    def _onchange_current_warehouse_id(self):
        if self.current_warehouse_id:
            self.shelf_id = False
            self.box_id = False

    @api.onchange("shelf_id")
    def _onchange_shelf_id(self):
        if self.shelf_id:
            self.box_id = False
            if self.shelf_id.warehouse_id != self.current_warehouse_id:
                self.current_warehouse_id = self.shelf_id.warehouse_id

    @api.constrains("box_id", "shelf_id", "current_warehouse_id")
    def _check_warehouse_hierarchy(self):
        for document in self:
            if document.box_id:
                if document.box_id.shelf_id != document.shelf_id:
                    raise ValidationError(_("Box must belong to the selected shelf"))
                if document.box_id.warehouse_id != document.current_warehouse_id:
                    raise ValidationError(
                        _("Box warehouse must match document warehouse")
                    )

    def name_get(self):
        result = []
        for document in self:
            name = f"[{document.code}] {document.name}"
            if document.quantity > 1:
                name += f" (Qty: {document.quantity})"
            result.append((document.id, name))
        return result

    @api.model
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        args = args or []
        if name:
            documents = self.search(
                ["|", ("name", operator, name), ("code", operator, name)] + args,
                limit=limit,
            )
        else:
            documents = self.search(args, limit=limit)
        return documents.name_get()

    def action_make_available(self):
        if self.state == "draft":
            self.state = "available"
        else:
            raise ValidationError(_("Only draft documents can be made available"))

    def action_return_document(self):
        if self.current_borrowing_line_ids:
            raise ValidationError(_("Cannot return a document with active borrowings"))
        if self.transfer_line_ids.filtered(
            lambda t: t.transfer_id.state == "in_progress"
        ):
            raise ValidationError(_("Cannot return a document in transfer"))
        self.state = "returned"

    def action_view_transfers(self):
        transfer_ids = self.transfer_line_ids.mapped("transfer_id.id")
        return {
            "name": _("Transfer History"),
            "type": "ir.actions.act_window",
            "res_model": "document.transfer",
            "view_mode": "list,form",
            "domain": [("id", "in", transfer_ids)],
            "context": {"create": False},
        }

    def action_view_borrowings(self):
        # collect all borrowing record IDs that reference this document
        borrowing_ids = self.borrowing_line_ids.mapped("borrowing_id.id")
        return {
            "name": _("Borrowing History"),
            "type": "ir.actions.act_window",
            "res_model": "document.borrowing",
            "view_mode": "list,form",
            "domain": [("id", "in", borrowing_ids)],
            "context": {"create": False},
        }

    def action_configure_central_warehouse(self):
        """Quick action to open central warehouse configuration"""
        return {
            "name": _("Document Configuration"),
            "type": "ir.actions.act_window",
            "res_model": "document.configuration",
            "view_mode": "form",
            "target": "new",
        }

    def action_view_destructions(self):
        """View destruction history for this document"""
        destruction_ids = self.destruction_line_ids.mapped("destruction_id.id")
        return {
            "name": _("Destruction History"),
            "type": "ir.actions.act_window",
            "res_model": "document.destruction",
            "view_mode": "list,form",
            "domain": [("id", "in", destruction_ids)],
            "context": {"create": False},
        }

    def action_create_destruction(self):
        """Quick action to create destruction record for this document"""
        if self.available_quantity <= 0:
            raise ValidationError(
                _("No available copies to destroy for document %s") % self.name
            )

        return {
            "name": _("Create Destruction Record"),
            "type": "ir.actions.act_window",
            "res_model": "document.destruction",
            "view_mode": "form",
            "context": {
                "default_line_ids": [
                    (
                        0,
                        0,
                        {
                            "document_id": self.id,
                            "quantity_destroyed": min(1, self.available_quantity),
                        },
                    )
                ],
            },
            "target": "current",
        }

    def action_download_qr_code(self):
        """Download the QR code as a PNG file"""
        self.ensure_one()
        if not self.qr_code:
            raise ValidationError(_("QR Code not available for this document"))

        filename = f"QR_{self.code}_{self.name}.png"
        # Clean filename from special characters
        filename = "".join(
            c for c in filename if c.isalnum() or c in (" ", "-", "_", ".")
        ).rstrip()

        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/document.document/{self.id}/qr_code/{filename}?download=true",
            "target": "self",
        }
