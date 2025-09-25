from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class DocumentTransfer(models.Model):
    _name = "document.transfer"
    _description = "Document Transfer"
    _order = "create_date desc"

    name = fields.Char(
        string="Transfer Reference",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _("New"),
        help="Unique reference for the transfer",
    )

    transfer_type = fields.Selection(
        [
            ("document", "Documents"),
            ("box", "Boxes"),
        ],
        string="Transfer Type",
        required=True,
        default="document",
        help="Type of items being transferred",
    )

    from_warehouse_id = fields.Many2one(
        "document.warehouse",
        string="From Warehouse",
        required=True,
        help="Source warehouse",
    )

    to_warehouse_id = fields.Many2one(
        "document.warehouse",
        string="To Warehouse",
        required=True,
        help="Destination warehouse",
    )

    # Document transfer lines
    document_line_ids = fields.One2many(
        "document.transfer.line",
        "transfer_id",
        string="Document Lines",
        help="Documents to be transferred",
    )

    # Box transfer lines
    box_line_ids = fields.One2many(
        "document.transfer.box.line",
        "transfer_id",
        string="Box Lines",
        help="Boxes to be transferred",
    )

    transfer_date = fields.Date(
        string="Transfer Date",
        default=fields.Datetime.now,
        required=True,
        help="Date and time of transfer initiation",
    )

    actual_arrival_date = fields.Date(
        string="Arrival Date",
        readonly=True,
        help="Date and time of arrival at destination",
    )

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("in_progress", "In Progress"),
            ("completed", "Completed"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        default="draft",
        required=True,
    )

    reason = fields.Text(
        string="Transfer Reason",
        help="Reason for the transfer",
    )

    customer_id = fields.Many2one(
        "res.partner",
        domain=[("is_company", "=", True)],
        string="Customer",
        required=True,
        help="Customer for the transfer",
    )

    carrier = fields.Char(
        string="Carrier",
        readonly=True,
        help="Transport carrier or method",
    )

    tracking_number = fields.Char(
        string="Tracking Number",
        readonly=True,
        help="Tracking number for the shipment",
    )

    # Computed fields for totals
    total_documents = fields.Integer(
        string="Total Documents",
        compute="_compute_totals",
        store=True,
        help="Total number of documents being transferred",
    )

    total_boxes = fields.Integer(
        string="Total Boxes",
        compute="_compute_totals",
        store=True,
        help="Total number of boxes being transferred",
    )

    total_document_quantity = fields.Integer(
        string="Total Document Quantity",
        compute="_compute_totals",
        store=True,
        help="Total quantity of documents being transferred",
    )

    @api.model
    def create(self, vals):
        if vals.get("name", _("New")) == _("New"):
            vals["name"] = self.env["ir.sequence"].next_by_code(
                "document.transfer"
            ) or _("New")
        return super(DocumentTransfer, self).create(vals)

    @api.depends("document_line_ids", "box_line_ids", "document_line_ids.quantity")
    def _compute_totals(self):
        for transfer in self:
            transfer.total_documents = len(transfer.document_line_ids)
            transfer.total_boxes = len(transfer.box_line_ids)
            transfer.total_document_quantity = sum(
                transfer.document_line_ids.mapped("quantity")
            )

    @api.constrains("from_warehouse_id", "to_warehouse_id")
    def _check_warehouses(self):
        for transfer in self:
            if transfer.from_warehouse_id == transfer.to_warehouse_id:
                raise ValidationError(
                    _("Source and destination warehouses cannot be the same")
                )

    @api.constrains("document_line_ids", "box_line_ids", "transfer_type")
    def _check_transfer_lines(self):
        for transfer in self:
            if transfer.transfer_type == "box" and not transfer.box_line_ids:
                raise ValidationError(_("Box transfer must have at least one box line"))
            if transfer.transfer_type == "document" and transfer.box_line_ids:
                raise ValidationError(_("Document transfer cannot have box lines"))
            if transfer.transfer_type == "box" and transfer.document_line_ids:
                raise ValidationError(_("Box transfer cannot have document lines"))

    @api.onchange("transfer_type")
    def _onchange_transfer_type(self):
        """Clear lines when transfer type changes"""
        if self.transfer_type == "document":
            self.box_line_ids = [(5, 0, 0)]
        elif self.transfer_type == "box":
            self.document_line_ids = [(5, 0, 0)]

    @api.onchange("from_warehouse_id")
    def _onchange_from_warehouse_id(self):
        """Clear lines when source warehouse changes"""
        self.document_line_ids = [(5, 0, 0)]
        self.box_line_ids = [(5, 0, 0)]

    @api.onchange("to_warehouse_id")
    def _onchange_to_warehouse_id(self):
        """Clear destination locations when destination warehouse changes"""
        for line in self.document_line_ids:
            line.destination_shelf_id = False
            line.destination_box_id = False

    def action_start_transfer(self):
        """Start the transfer process"""
        for transfer in self:
            if transfer.state != "draft":
                raise UserError(_("Only draft transfers can be started"))

            if transfer.transfer_type == "document":
                transfer._validate_document_transfer_basic()
            elif transfer.transfer_type == "box":
                transfer._validate_box_transfer_basic()

            transfer.write({"state": "in_progress"})

    def _validate_document_transfer_basic(self):
        """Basic validation for document transfer (without destination checks)"""
        for line in self.document_line_ids:
            # Check if document is available for transfer
            if line.document_id.state not in ["available"]:
                raise UserError(
                    _("Document '%s' is not available for transfer")
                    % line.document_id.name
                )

            # Check if document is in the specified source warehouse
            if line.document_id.current_warehouse_id != self.from_warehouse_id:
                raise UserError(
                    _("Document '%s' is not in the specified source warehouse")
                    % line.document_id.name
                )

            # Check if requested quantity is available
            if line.quantity > line.document_id.available_quantity:
                raise UserError(
                    _(
                        "Requested quantity (%d) for document '%s' exceeds available quantity (%d)"
                    )
                    % (
                        line.quantity,
                        line.document_id.name,
                        line.document_id.available_quantity,
                    )
                )

    def _validate_document_transfer_complete(self):
        """Complete validation for document transfer including destination checks"""
        self._validate_document_transfer_basic()

        for line in self.document_line_ids:
            # Check if destination shelf and box are specified
            if not line.destination_shelf_id:
                raise ValidationError(
                    _("Document line for '%s' must have destination shelf specified")
                    % line.document_id.name
                )

            if not line.destination_box_id:
                raise ValidationError(
                    _("Document line for '%s' must have destination box specified")
                    % line.document_id.name
                )

            # Check destination box capacity
            if line.quantity > line.destination_box_id.available_space:
                raise ValidationError(
                    _(
                        "Destination box '%s' does not have enough space for %d documents. Available space: %d"
                    )
                    % (
                        line.destination_box_id.name,
                        line.quantity,
                        line.destination_box_id.available_space,
                    )
                )

            # Check if destination shelf belongs to destination warehouse
            if line.destination_shelf_id.warehouse_id != self.to_warehouse_id:
                raise UserError(
                    _(
                        "Destination shelf '%s' does not belong to the destination warehouse '%s'"
                    )
                    % (line.destination_shelf_id.name, self.to_warehouse_id.name)
                )

            # Check if destination box belongs to destination shelf
            if line.destination_box_id.shelf_id != line.destination_shelf_id:
                raise UserError(
                    _(
                        "Destination box '%s' does not belong to the destination shelf '%s'"
                    )
                    % (line.destination_box_id.name, line.destination_shelf_id.name)
                )

    def _validate_box_transfer_basic(self):
        """Basic validation for box transfer"""
        for line in self.box_line_ids:
            # Check if box is in the specified source warehouse
            if line.box_id.warehouse_id != self.from_warehouse_id:
                raise UserError(
                    _("Box '%s' is not in the specified source warehouse")
                    % line.box_id.name
                )

            # Check if box has documents that are borrowed
            borrowed_docs = line.box_id.document_ids.filtered(
                lambda d: d.state in ["partially_borrowed", "fully_borrowed"]
            )
            if borrowed_docs:
                raise UserError(
                    _("Box '%s' contains borrowed documents and cannot be transferred")
                    % line.box_id.name
                )

    def _validate_box_transfer_complete(self):
        """Complete validation for box transfer including destination checks"""
        self._validate_box_transfer_basic()

        for line in self.box_line_ids:
            # Check if destination shelf is specified
            if not line.destination_shelf_id:
                raise UserError(
                    _("Box line for '%s' must have destination shelf specified")
                    % line.box_id.name
                )

            # Check if destination shelf belongs to destination warehouse
            if line.destination_shelf_id.warehouse_id != self.to_warehouse_id:
                raise UserError(
                    _(
                        "Destination shelf '%s' does not belong to the destination warehouse '%s'"
                    )
                    % (line.destination_shelf_id.name, self.to_warehouse_id.name)
                )

    def action_complete_transfer(self):
        """Complete the transfer and update locations"""
        for transfer in self:
            if transfer.state != "in_progress":
                raise UserError(_("Only in-progress transfers can be completed"))

            # Validate transfer lines have required destinations before completing
            if transfer.transfer_type == "document":
                if not transfer.document_line_ids:
                    raise UserError(
                        _("Document transfer must have at least one document line")
                    )
                transfer._validate_document_transfer_complete()
                transfer._complete_document_transfer()
            elif transfer.transfer_type == "box":
                if not transfer.box_line_ids:
                    raise UserError(_("Box transfer must have at least one box line"))
                transfer._validate_box_transfer_complete()
                transfer._complete_box_transfer()

            transfer.write(
                {"state": "completed", "actual_arrival_date": fields.Datetime.now()}
            )

    def _complete_document_transfer(self):
        """Complete document transfer by updating warehouse, shelf, and box"""
        for line in self.document_line_ids:
            # Get destination location info
            dest_info = line._prepare_destination_location_info()

            if line.quantity == line.document_id.quantity:
                # Transfer entire document
                line.document_id.write(
                    {
                        "current_warehouse_id": dest_info["destination_warehouse_id"],
                        "shelf_id": dest_info["destination_shelf_id"],
                        "box_id": dest_info["destination_box_id"],
                    }
                )
            else:
                # For partial transfers, create a new document record for the transferred quantity
                # and reduce the quantity of the original document
                transferred_doc = line.document_id.copy(
                    {
                        "quantity": line.quantity,
                        "current_warehouse_id": dest_info["destination_warehouse_id"],
                        "shelf_id": dest_info["destination_shelf_id"],
                        "box_id": dest_info["destination_box_id"],
                        "code": f"{line.document_id.code}-{self.name}",
                        "name": line.document_id.name,
                        "destroyed_quantity": 0,
                        "borrowed_quantity": 0,
                    }
                )

                # Reduce quantity of original document
                line.document_id.write(
                    {"quantity": line.document_id.quantity - line.quantity}
                )

                # Log the transfer in chatter
                line.document_id.message_post(
                    body=_("Partially transferred %d copies to %s via transfer %s")
                    % (line.quantity, dest_info["destination_warehouse_id"], self.name)
                )
                transferred_doc.message_post(
                    body=_("Created from partial transfer of %s via transfer %s")
                    % (line.document_id.code, self.name)
                )

    def _complete_box_transfer(self):
        """Complete box transfer by updating warehouse hierarchy"""
        # Find corresponding shelf structure in destination warehouse
        for line in self.box_line_ids:
            line.box_id.write(
                {
                    "shelf_id": line.destination_shelf_id.id,
                }
            )

    def action_cancel_transfer(self):
        """Cancel the transfer"""
        for transfer in self:
            if transfer.state not in ["draft", "in_progress"]:
                raise UserError(
                    _("Only draft or in-progress transfers can be cancelled")
                )
            transfer.write({"state": "cancelled"})

    def action_reset_to_draft(self):
        """Reset transfer to draft state"""
        for transfer in self:
            if transfer.state != "cancelled":
                raise UserError(_("Only cancelled transfers can be reset to draft"))
            transfer.write({"state": "draft"})

    def action_auto_assign_destinations(self):
        """Auto-assign destination shelves and boxes for all document lines"""
        self.ensure_one()
        if self.transfer_type != "document":
            raise UserError(
                _("Auto-assignment is only available for document transfers")
            )

        assigned_count = 0
        for line in self.document_line_ids:
            if not line.destination_shelf_id or not line.destination_box_id:
                # Find available shelves in destination warehouse
                available_shelves = self.env["document.shelf"].search(
                    [("warehouse_id", "=", self.to_warehouse_id.id)]
                )

                for shelf in available_shelves:
                    # Find boxes with available space
                    available_boxes = shelf.box_ids.filtered(
                        lambda b: b.available_space >= line.quantity
                    )

                    if available_boxes:
                        # Choose the box with the least available space (best fit)
                        best_box = min(available_boxes, key=lambda b: b.available_space)
                        line.write(
                            {
                                "destination_shelf_id": shelf.id,
                                "destination_box_id": best_box.id,
                            }
                        )
                        assigned_count += 1
                        break

        if assigned_count > 0:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Auto-Assignment Complete"),
                    "message": _(
                        "Successfully assigned destinations for %d document lines."
                    )
                    % assigned_count,
                    "type": "success",
                },
            }
        else:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Auto-Assignment Failed"),
                    "message": _(
                        "No suitable destinations found for the documents. Please check box capacities."
                    ),
                    "type": "warning",
                },
            }

    def name_get(self):
        result = []
        for transfer in self:
            if transfer.transfer_type == "document":
                count_info = f"{transfer.total_documents} docs"
            else:
                count_info = f"{transfer.total_boxes} boxes"
            name = f"{transfer.name} - {count_info}"
            result.append((transfer.id, name))
        return result
