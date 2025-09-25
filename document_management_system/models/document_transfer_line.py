from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class DocumentTransferLine(models.Model):
    _name = "document.transfer.line"
    _description = "Document Transfer Line"
    _order = "create_date desc"

    sequence = fields.Integer(string="Sequence", default=10)

    transfer_id = fields.Many2one(
        "document.transfer",
        string="Transfer",
        ondelete="cascade",
    )

    document_id = fields.Many2one(
        "document.document",
        string="Document",
        domain="[('current_warehouse_id', '=', parent.from_warehouse_id), ('state', '=', 'available'), ('customer_id', '=', parent.customer_id)]",
        help="Document to be transferred",
    )

    quantity = fields.Integer(
        string="Quantity",
        default=1,
        help="Quantity of documents to transfer",
    )

    available_quantity = fields.Integer(
        string="Available Quantity",
        related="document_id.available_quantity",
        help="Available quantity for transfer",
    )

    # Source location fields (automatically filled from document)
    current_shelf_id = fields.Many2one(
        "document.shelf",
        string="Current Shelf",
        related="document_id.shelf_id",
        readonly=True,
        help="Current shelf of the document",
    )

    current_box_id = fields.Many2one(
        "document.box",
        string="Current Box",
        related="document_id.box_id",
        readonly=True,
        help="Current box of the document",
    )

    # Destination location fields
    destination_shelf_id = fields.Many2one(
        "document.shelf",
        string="Destination Shelf",
        domain="[('warehouse_id', '=', parent.to_warehouse_id)]",
        help="Destination shelf for the document",
    )

    destination_box_id = fields.Many2one(
        "document.box",
        string="Destination Box",
        domain="[('shelf_id', '=', destination_shelf_id)]",
        help="Destination box for the document",
    )

    # Computed fields for better UX
    destination_box_available_space = fields.Integer(
        string="Available Space in Destination Box",
        related="destination_box_id.available_space",
        readonly=True,
        help="Available space in the destination box",
    )

    destination_box_is_full = fields.Boolean(
        string="Destination Box is Full",
        related="destination_box_id.is_full",
        readonly=True,
        help="Whether the destination box is at capacity",
    )

    @api.constrains("quantity")
    def _check_quantity(self):
        for line in self:
            if line.quantity <= 0:
                raise ValidationError(_("Quantity must be greater than 0"))
            if line.quantity > line.document_id.available_quantity:
                raise ValidationError(
                    _("Quantity cannot exceed available quantity (%d)")
                    % line.document_id.available_quantity
                )

    @api.constrains("destination_box_id", "quantity")
    def _check_destination_box_capacity(self):
        for line in self:
            if line.destination_box_id and line.quantity:
                if line.quantity > line.destination_box_id.available_space:
                    raise ValidationError(
                        _(
                            "Destination box '%s' does not have enough space. "
                            "Available space: %d, Required: %d"
                        )
                        % (
                            line.destination_box_id.name,
                            line.destination_box_id.available_space,
                            line.quantity,
                        )
                    )

    @api.constrains("destination_shelf_id", "destination_box_id")
    def _check_destination_hierarchy(self):
        """Ensure destination shelf and box are properly related"""
        for line in self:
            if line.destination_box_id and line.destination_shelf_id:
                if line.destination_box_id.shelf_id != line.destination_shelf_id:
                    raise ValidationError(
                        _(
                            "Destination box must belong to the selected destination shelf"
                        )
                    )

    @api.onchange("document_id")
    def _onchange_document_id(self):
        if self.document_id:
            self.quantity = min(1, self.document_id.available_quantity)
            # Clear destination fields to force user to select them
            self.destination_shelf_id = False
            self.destination_box_id = False

    @api.onchange("destination_shelf_id")
    def _onchange_destination_shelf_id(self):
        """Reset destination box when shelf changes"""
        if self.destination_shelf_id:
            self.destination_box_id = False

    @api.onchange("transfer_id")
    def _onchange_transfer_id(self):
        """Clear destination fields when transfer changes"""
        if self.transfer_id:
            self.destination_shelf_id = False
            self.destination_box_id = False

    def name_get(self):
        result = []
        for line in self:
            if line.document_id:
                name = f"{line.document_id.name} (Qty: {line.quantity})"
                if line.destination_shelf_id and line.destination_box_id:
                    name += f" → {line.destination_shelf_id.name}/{line.destination_box_id.name}"
            else:
                name = f"Transfer Line {line.id}"
            result.append((line.id, name))
        return result

    def _prepare_destination_location_info(self):
        """Prepare destination location information for transfer completion"""
        self.ensure_one()
        return {
            "destination_warehouse_id": self.destination_shelf_id.warehouse_id.id,
            "destination_shelf_id": self.destination_shelf_id.id,
            "destination_box_id": self.destination_box_id.id,
        }

    def action_suggest_destination_box(self):
        """Suggest an available box in the destination shelf"""
        self.ensure_one()
        if not self.destination_shelf_id:
            raise ValidationError(_("Please select a destination shelf first"))

        # Find boxes with available space
        available_boxes = self.destination_shelf_id.box_ids.filtered(
            lambda b: b.available_space >= self.quantity
        )

        if available_boxes:
            # Choose the box with the least available space (best fit)
            best_box = min(available_boxes, key=lambda b: b.available_space)
            self.destination_box_id = best_box.id
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Box Suggested"),
                    "message": _(
                        'Box "%s" has been suggested as it has %d available spaces.'
                    )
                    % (best_box.name, best_box.available_space),
                    "type": "success",
                },
            }
        else:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("No Available Box"),
                    "message": _(
                        "No box in the selected shelf has enough space for %d documents."
                    )
                    % self.quantity,
                    "type": "warning",
                },
            }
