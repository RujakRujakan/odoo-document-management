from odoo import api, fields, models, _
from odoo.exceptions import UserError

class DocumentRejectWizard(models.TransientModel):
    _name = "document.reject.wizard"
    _description = "Reject Document Wizard"

    rejection_reason = fields.Text(string="Rejection Reason", required=True)
    document_id = fields.Many2one("document.document", string="Document", required=True)
    code = fields.Char(related="document_id.code", string="Code", store=False, readonly=True)
    name = fields.Char(related="document_id.name", string="Name", store=False, readonly=True)
    document_type = fields.Selection(related="document_id.document_type", string="Type", store=False, readonly=True)
    customer_id = fields.Many2one(related="document_id.customer_id", string="Customer", store=False, readonly=True)
    created_date = fields.Date(related="document_id.created_date", string="Code", store=False, readonly=True)
    quantity = fields.Integer(related="document_id.quantity", string="Name", store=False, readonly=True)

    def action_confirm_reject(self):
        self.ensure_one()
        doc = self.document_id
        if not doc:
            raise UserError(_("No document to reject."))
        doc.state = "rejected"
        if hasattr(doc, "is_return_requested"):
            doc.is_return_requested = False
        doc.admin_message = self.rejection_reason
        doc.message_post(body=_("Document rejected by admin.\nReason: %s") % self.rejection_reason)
    
        return {"type": "ir.actions.act_window_close"}

