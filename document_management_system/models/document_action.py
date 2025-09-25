from datetime import date

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class DocumentDestruction(models.Model):
    _name = "document.destruction"
    _description = "Document Destruction Record"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "destruction_date desc, id desc"

    document_id = fields.Many2one(
        "document.document",
        string="Document",
        domain="[('state', 'in', ['available', 'partially_borrowed']), ('is_transfer', '=', False), ('customer_id', '=', parent.customer_id)]",
        help="Document to be destroyed",
    )

    name = fields.Char(
        string="Reference",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _("New"),
        tracking=True,
        help="Reference number for this destruction record",
    )

    destruction_date = fields.Date(
        string="Date",
        required=True,
        default=fields.Date.context_today,
        tracking=True,
        help="Date when documents were destroyed",
    )

    destruction_type = fields.Selection(
        [
            ("destroyed", "Physically Destroyed"), 
            ("shredded", "Shredded"),
            ("burned", "Burned"),
            ("recycled", "Recycled"),
            ("other", "Other"),
        ],
        string="Method",
        required=True,
        default="destroyed",
        tracking=True,
        help="Method used to destroy the documents",
    )

    reason = fields.Selection(
        [
            ("retention_expired", "Retention Period Expired"),
            ("damaged", "Damaged Beyond Repair"),
            ("obsolete", "Obsolete/Superseded"),
            ("legal_requirement", "Legal Requirement"),
            ("privacy_protection", "Privacy Protection"),
            ("space_management", "Space Management"),
            ("other", "Other"),
        ],
        string="Reason",
        required=True,
        tracking=True,
        help="Reason for document destruction",
    )

    description = fields.Text(
        string="Description",
        help="Additional notes about the destruction process",
    )

    responsible_user_id = fields.Many2one(
        "res.users",
        string="Responsible",
        required=True,
        default=lambda self: self.env.user,
        tracking=True,
        help="Person responsible for the destruction",
    )

    customer_id = fields.Many2one(
        "res.partner",
        domain=[("is_company", "=", True)],
        string="Customer",
        required=True,
        tracking=True,
        help="Person who have the document",
    )

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("confirmed", "Confirmed"),
            ("done", "Completed"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        default="draft",
        required=True,
        tracking=True,
        help="Status of the destruction record",
    )

    line_ids = fields.One2many(
        "document.destruction.line",
        "destruction_id",
        string="Documents",
        help="List of documents and quantities to be destroyed",
    )

    total_documents = fields.Integer(
        string="Documents",
        compute="_compute_totals",
        store=True,
        help="Total number of document types",
    )

    total_quantity = fields.Integer(
        string="Quantity",
        compute="_compute_totals",
        store=True,
        help="Total quantity of all documents",
    )

    quantity_destroyed = fields.Integer(
        string="Destroyed",
        compute="_compute_totals",
        store=True,
        readonly=True,
    )

    available_quantity = fields.Integer(
        string="Available",
        compute="_compute_totals",
        store=True,
        readonly=True,
    )

    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )
    
    @api.model
    def create(self, vals):
        if vals.get("name", _("New")) == _("New"):
            vals["name"] = self.env["ir.sequence"].next_by_code(
                "document.destruction"
            ) or _("New")
        return super().create(vals)

    @api.depends("line_ids", "line_ids.total_quantity", "line_ids.quantity_destroyed", "line_ids.available_quantity")
    def _compute_totals(self):
        for record in self:
            record.total_documents = len(record.line_ids)
            record.available_quantity = sum(q or 0 for q in record.line_ids.mapped("available_quantity"))
            record.total_quantity = sum(q or 0 for q in record.line_ids.mapped("total_quantity"))
            record.quantity_destroyed = sum(q or 0 for q in record.line_ids.mapped("quantity_destroyed"))

    def action_confirm(self):
        """Confirm the destruction record"""
        if not self.line_ids:
            raise UserError(_("You must add at least one document to destroy."))
        
        for line in self.line_ids:
            if line.quantity_destroyed <= 0:
                raise UserError(_("Quantity to destroy must be greater than 0."))
            if line.quantity_destroyed > line.available_quantity:
                raise UserError(
                    _("Cannot destroy more copies than available for document %s. "
                      "Available: %d, Requested: %d") % (
                        line.document_id.name,
                        line.available_quantity,
                        line.quantity_destroyed
                    )
                )
        
        self.state = "confirmed"
        self.message_post(
            body=_("Destruction record confirmed with %d documents.") % self.total_quantity
        )

    def action_complete(self):
        """Mark destruction as completed and update document quantities"""
        if self.state != "confirmed":
            raise UserError(_("Only confirmed destructions can be completed."))
        
        for line in self.line_ids:
            # Update document's destroyed quantity
            line.document_id.destroyed_quantity = (
                line.document_id.destroyed_quantity + line.quantity_destroyed
            )
            
            # Recalculate document status
            line.document_id._compute_available_quantity()
            line.document_id._compute_state()
        
        self.state = "done"
        self.message_post(
            body=_("Destruction completed. %d documents have been destroyed.") % self.total_quantity
        )

    def action_cancel(self):
        """Cancel the destruction record"""
        if self.state == "done":
            raise UserError(_("Cannot cancel a completed destruction."))
        
        self.state = "cancelled"
        self.message_post(body=_("Destruction record cancelled."))

    def action_reset_to_draft(self):
        """Reset to draft state"""
        if self.state == "done":
            raise UserError(_("Cannot reset a completed destruction to draft."))
        
        self.state = "draft"

    # def unlink(self):
    #     """Prevent deletion of completed destructions"""
    #     if any(record.state == "done" for record in self):
    #         raise UserError(_("Cannot delete completed destruction records."))
    #     return super().unlink()


class DocumentDestructionLine(models.Model):
    _name = "document.destruction.line"
    _description = "Document Destruction Line"
    _order = "sequence, id"

    sequence = fields.Integer(string="Sequence", default=10)
    
    destruction_id = fields.Many2one(
        "document.destruction",
        string="Destruction Record",
        required=True,
        ondelete="cascade",
        index=True,
    )

    document_id = fields.Many2one(
        "document.document",
        string="Document",
        domain="[('state', '=', 'available'), ('customer_id', '=', parent.customer_id)]",
        help="Document to be destroyed",
    )

    total_quantity = fields.Integer(
        string="Total Quantity",
        related="document_id.quantity",
        readonly=True,
        store=True,
        help="Current total quantity of the document",
    )

    available_quantity = fields.Integer(
        string="Available", 
        related="document_id.available_quantity",
        readonly=True,
        store=True,
        help="Available quantity that can be destroyed",
    )

    quantity_destroyed = fields.Integer(
        string="Destroy",
        required=True,
        store=True,
        help="Number of copies to be destroyed",
    )

    # Related fields for easier access
    document_code = fields.Char(
        string="Document Code",
        related="document_id.code",
        readonly=True,
    )

    document_type = fields.Selection(
        string="Type",
        related="document_id.document_type", 
        readonly=True,
    )

    warehouse_id = fields.Many2one(
        string="Warehouse",
        related="document_id.current_warehouse_id",
        readonly=True,
    )

    destruction_date = fields.Date(
        string="Date",
        related="destruction_id.destruction_date",
        readonly=True,
    )

    state = fields.Selection(
        related="destruction_id.state",
        readonly=True,
    )

    @api.constrains("quantity_destroyed", "available_quantity")
    def _check_quantity_destroyed(self):
        for line in self:
            if line.quantity_destroyed <= 0:
                raise ValidationError(
                    _("Quantity to destroy must be greater than 0.")
                )

    @api.onchange("document_id")
    def _onchange_document_id(self):
        """Set default quantity when document is selected"""
        if self.document_id and self.document_id.available_quantity > 0:
            self.quantity_destroyed = min(1, self.document_id.available_quantity)
        if self.document_id.is_transfer:
            self.document_id = False
            return {
                "warning": {
                    "title": _("Document in transfer"),
                    "message": (
                        "This document is in transfer and cannot borrowed for now."
                    ),
                }
            }

    def name_get(self):
        result = []
        for line in self:
            name = f"{line.document_id.name} (Qty: {line.quantity_destroyed})"
            result.append((line.id, name))
        return result
