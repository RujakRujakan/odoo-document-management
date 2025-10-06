from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class DocumentBorrowing(models.Model):
    _name = "document.borrowing"
    _description = "Document Borrowing"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc"

    name = fields.Char(
        string="Borrowing Reference",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _("New"),
        help="Unique reference for the borrowing record",
    )

    customer_id = fields.Many2one(
        "res.partner",
        domain=[("is_company", "=", True)],
        string="Customer",
        default=lambda self: self.env.user.partner_id.parent_id.id,
        required=True,
        help="Person borrowing the documents",
    )

    borrowing_line_ids = fields.One2many(
        "document.borrowing.line",
        "borrowing_id",
        string="Borrowing Lines",
        help="Documents being borrowed",
    )

    borrow_date = fields.Date(
        string="Borrow Date",
        default=fields.Date.context_today,
        required=True,
        tracking=True,
        help="Date when documents were borrowed",
    )

    return_date = fields.Date(
        string="Return Date",
        required=True,
        tracking=True,
        default=lambda self: fields.Date.context_today(self) + timedelta(days=7),
        help="Date for document return",
    )

    actual_return_date = fields.Date(
        string="Actual Return Date",
        readonly=True,
        tracking=True,
        help="Actual date when all documents were returned",
    )

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("borrowed", "Borrowed"),
            ("partially_returned", "Partially Returned"),
            ("returned", "Returned"),
            ("overdue", "Overdue"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        default="draft",
        required=True,
        tracking=True,
        compute="_compute_state",
        store=True,
    )

    purpose = fields.Text(
        string="Purpose",
        help="Purpose of borrowing the documents",
    )

    notes = fields.Text(string="Notes", help="Additional notes about the borrowing")

    approved_by_id = fields.Many2one(
        "res.users",
        string="Approved By",
        readonly=True,
        help="User who approved the borrowing",
    )

    approval_date = fields.Datetime(
        string="Approval Date", readonly=True, help="Date and time of approval"
    )

    days_borrowed = fields.Integer(
        string="Days Borrowed",
        compute="_compute_days_borrowed",
        help="Number of days the documents have been borrowed",
    )

    is_overdue = fields.Boolean(
        string="Is Overdue",
        compute="_compute_is_overdue",
        help="Whether the borrowing is overdue",
    )

    overdue_days = fields.Integer(
        string="Overdue Days",
        compute="_compute_overdue_days",
        help="Number of days overdue",
    )

    total_documents = fields.Integer(
        string="Total Documents",
        compute="_compute_totals",
        help="Total number of document types being borrowed",
    )

    total_quantity = fields.Integer(
        string="Total Quantity",
        compute="_compute_totals",
        help="Total quantity of all documents being borrowed",
    )

    total_returned = fields.Integer(
        string="Total Returned",
        compute="_compute_totals",
        help="Total quantity returned",
    )

    total_remaining = fields.Integer(
        string="Total Remaining",
        compute="_compute_totals",
        help="Total quantity remaining to be returned",
    )

    user_state = fields.Selection(
        [('draft', 'Draft'), ('send', 'Send')],
        string='State',
        default='draft',
        required=True,
        tracking=True,
        help='User-level status: draft=user editing(hidden from admin), send=user submitted(visible to admin)'
    )

    combined_state = fields.Selection([
        ('draft', 'Draft'),
        ('send', 'Send'),
        ('borrowed', 'Borrowed'),
        ('partially_returned', 'Partially Returned'),
        ('returned', 'Returned'),
        ('overdue', 'Overdue'),
        ('cancelled', 'Cancelled'),
    ], string='State', compute='_compute_combined_state', store=True)

    @api.model
    def create(self, vals):
        if vals.get('name', _('New')) == _('New'):
            vals['name'] = self.env['ir.sequence'].next_by_code('document.borrowing') or _('New')
        if 'user_state' not in vals:
            vals['user_state'] = 'draft'
        return super(DocumentBorrowing, self).create(vals)

    def action_user_send(self):
        for rec in self:
            rec.user_state = 'send'
            rec.message_post(body=_("Borrowing submitted by user (Send)"))
    
    def action_user_set_draft(self):
        for rec in self:
            rec.user_state = 'draft'
            rec.message_post(body=_("Borrowing reverted to Draft by user"))

    @api.depends('user_state', 'state', 'create_uid')
    def _compute_combined_state(self):
        for rec in self:
            if not rec.create_uid or not rec.create_uid.id:
                if rec.user_state == 'draft':
                    rec.combined_state = 'draft'
                elif rec.user_state == 'send':
                    rec.combined_state = 'send' if rec.state == 'draft' else rec.state
                else:
                    rec.combined_state = False
                continue
            try:
                created_by_customer = rec.create_uid.has_group('document_management_system.group_customer')
            except Exception:
                created_by_customer = False
    
            if not created_by_customer:
                rec.combined_state = rec.state
            else:
                if rec.user_state == 'draft':
                    rec.combined_state = 'draft'
                elif rec.user_state == 'send':
                    rec.combined_state = 'send' if rec.state == 'draft' else rec.state
                else:
                    rec.combined_state = False

    @api.depends("borrowing_line_ids.state")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for borrowing in self:
            if borrowing.state in ["cancelled"]:
                continue
            elif borrowing.state == "draft":
                continue
            elif not borrowing.borrowing_line_ids:
                borrowing.state = "draft"
            elif all(line.state == "returned" for line in borrowing.borrowing_line_ids):
                borrowing.state = "returned"
            elif any(line.state == "overdue" for line in borrowing.borrowing_line_ids):
                borrowing.state = "overdue"
            elif any(
                line.state == "partially_returned"
                for line in borrowing.borrowing_line_ids
            ):
                borrowing.state = "partially_returned"
            elif all(
                line.state in ["borrowed", "overdue", "partially_returned"]
                for line in borrowing.borrowing_line_ids
            ):
                borrowing.state = "borrowed"

    @api.depends("borrow_date", "actual_return_date")
    def _compute_days_borrowed(self):
        for borrowing in self:
            if borrowing.borrow_date:
                end_date = borrowing.actual_return_date or fields.Date.context_today(
                    self
                )
                if borrowing.state in ["borrowed", "overdue", "partially_returned"]:
                    borrowing.days_borrowed = (end_date - borrowing.borrow_date).days
                elif borrowing.actual_return_date:
                    borrowing.days_borrowed = (
                        borrowing.actual_return_date - borrowing.borrow_date
                    ).days
                else:
                    borrowing.days_borrowed = 0
            else:
                borrowing.days_borrowed = 0

    @api.depends(
        "return_date", "actual_return_date", "borrowing_line_ids.remaining_quantity"
    )
    def _compute_is_overdue(self):
        today = fields.Date.context_today(self)
        for borrowing in self:
            if (
                borrowing.state in ["borrowed", "partially_returned"]
                and any(
                    line.remaining_quantity > 0 for line in borrowing.borrowing_line_ids
                )
                and borrowing.return_date
                and borrowing.return_date < today
            ):
                borrowing.is_overdue = True
            else:
                borrowing.is_overdue = False

    @api.depends("return_date", "is_overdue")
    def _compute_overdue_days(self):
        today = fields.Date.context_today(self)
        for borrowing in self:
            if borrowing.is_overdue and borrowing.return_date:
                borrowing.overdue_days = (today - borrowing.return_date).days
            else:
                borrowing.overdue_days = 0

    @api.depends("borrowing_line_ids.quantity", "borrowing_line_ids.returned_quantity")
    def _compute_totals(self):
        for borrowing in self:
            borrowing.total_documents = len(borrowing.borrowing_line_ids)
            borrowing.total_quantity = sum(
                line.quantity for line in borrowing.borrowing_line_ids
            )
            borrowing.total_returned = sum(
                line.returned_quantity for line in borrowing.borrowing_line_ids
            )
            borrowing.total_remaining = (
                borrowing.total_quantity - borrowing.total_returned
            )

    @api.onchange("borrow_date")
    def _onchange_borrow_date(self):
        if self.borrow_date:
            # Default return date to 7 days from borrow date
            self.return_date = self.borrow_date + timedelta(days=7)

    @api.constrains("borrow_date", "return_date")
    def _check_dates(self):
        for borrowing in self:
            if borrowing.return_date and borrowing.return_date <= borrowing.borrow_date:
                raise ValidationError(_("Return date must be after borrow date"))

    @api.constrains("borrowing_line_ids")
    def _check_borrowing_lines(self):
        for borrowing in self:
            if not borrowing.borrowing_line_ids:
                raise ValidationError(
                    _("At least one document must be selected for borrowing")
                )

    def action_approve_borrowing(self):
        """Approve the borrowing request"""
        for borrowing in self:
            if borrowing.state != "draft":
                raise UserError(_("Only draft borrowing requests can be approved"))

            if not borrowing.borrowing_line_ids:
                raise UserError(_("Cannot approve borrowing without any documents"))

            # Check if enough copies are available for all documents
            for line in borrowing.borrowing_line_ids:
                if hasattr(line.document_id, "available_quantity"):
                    if line.quantity > line.document_id.available_quantity:
                        raise UserError(
                            _(
                                "Cannot approve borrowing. Only %d copies of '%s' are available, but %d copies requested."
                            )
                            % (
                                line.document_id.available_quantity,
                                line.document_id.name,
                                line.quantity,
                            )
                        )

            borrowing.write(
                {
                    "state": "borrowed",
                    "approved_by_id": self.env.user.id,
                    "approval_date": fields.Datetime.now(),
                }
            )

            # Update line states
            for line in borrowing.borrowing_line_ids:
                line.write({"state": "borrowed"})

    def action_return_all(self):
        """Return all borrowed documents"""
        for borrowing in self:
            if borrowing.state not in ["borrowed", "overdue", "partially_returned"]:
                raise UserError(
                    _(
                        "Only borrowed, overdue, or partially returned documents can be returned"
                    )
                )

            for line in borrowing.borrowing_line_ids:
                if line.remaining_quantity > 0:
                    line.action_return(line.remaining_quantity)

            # Set actual return date when all documents are fully returned
            if all(
                line.remaining_quantity == 0 for line in borrowing.borrowing_line_ids
            ):
                borrowing.actual_return_date = fields.Date.context_today(self)

    def action_cancel_borrowing(self):
        """Cancel the borrowing request"""
        for borrowing in self:
            if borrowing.state not in ["draft", "borrowed"]:
                raise UserError(_("Only draft or borrowed records can be cancelled"))

            if borrowing.state == "borrowed" and any(
                line.returned_quantity > 0 for line in borrowing.borrowing_line_ids
            ):
                raise UserError(
                    _(
                        "Cannot cancel borrowing with partial returns. Please return all copies first."
                    )
                )

            borrowing.write({"state": "cancelled"})
            for line in borrowing.borrowing_line_ids:
                line.write({"state": "cancelled"})

    def name_get(self):
        result = []
        for borrowing in self:
            name = f"{borrowing.name} - {borrowing.customer_id.name}"
            if borrowing.total_documents > 1:
                name += f" ({borrowing.total_documents} docs)"
            elif borrowing.borrowing_line_ids:
                name += f" - {borrowing.borrowing_line_ids[0].document_id.name}"
            result.append((borrowing.id, name))
        return result

    @api.model
    def _cron_check_overdue_documents(self):
        """Cron job to check and update overdue documents"""
        today = fields.Date.context_today(self)
        overdue_borrowings = self.search(
            [
                ("state", "in", ["borrowed", "partially_returned"]),
                ("return_date", "<", today),
                ("total_remaining", ">", 0),
            ]
        )

        for borrowing in overdue_borrowings:
            borrowing.write({"state": "overdue"})
            for line in borrowing.borrowing_line_ids:
                if line.remaining_quantity > 0:
                    line.write({"state": "overdue"})


class DocumentBorrowingLine(models.Model):
    _name = "document.borrowing.line"
    _description = "Document Borrowing Line"
    _order = "sequence, id"

    sequence = fields.Integer(string="Sequence", default=10)

    borrowing_id = fields.Many2one(
        "document.borrowing",
        string="Borrowing",
        ondelete="cascade",
    )

    document_id = fields.Many2one(
        "document.document",
        string="Document",
        required=True,
        domain="[('state', 'in', ['available', 'partially_borrowed']), ('is_transfer', '=', False), ('customer_id', '=', parent.customer_id)]",
        help="Document being borrowed",
    )

    quantity = fields.Integer(
        string="Quantity",
        default=1,
        required=True,
        help="Number of copies being borrowed",
    )

    available_quantity = fields.Integer(
        string="Available Quantity",
        compute="_compute_available_quantity",
        store=True,
        readonly=True,
        help="Number of copies available for borrowing",
    )

    returned_quantity = fields.Integer(
        string="Returned Quantity",
        default=0,
        help="Number of copies already returned",
    )

    remaining_quantity = fields.Integer(
        string="Remaining Quantity",
        compute="_compute_remaining_quantity",
        store=True,
        help="Number of copies still to be returned",
    )

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("borrowed", "Borrowed"),
            ("partially_returned", "Partially Returned"),
            ("returned", "Returned"),
            ("overdue", "Overdue"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        default="draft",
        required=True,
        compute="_compute_state",
        store=True,
    )

    _sql_constraints = [
        (
            "quantity_positive",
            "CHECK(quantity > 0)",
            "Quantity must be greater than 0!",
        ),
        (
            "returned_quantity_valid",
            "CHECK(returned_quantity >= 0 AND returned_quantity <= quantity)",
            "Returned quantity must be between 0 and borrowed quantity!",
        ),
        (
            "unique_document_per_borrowing",
            "UNIQUE(borrowing_id, document_id)",
            "Each document can only be added once per borrowing record!",
        ),
    ]

    @api.depends("document_id")
    def _compute_available_quantity(self):
        for line in self:
            if line.document_id and hasattr(line.document_id, "available_quantity"):
                line.available_quantity = line.document_id.available_quantity
            else:
                line.available_quantity = 0

    @api.depends("quantity", "returned_quantity")
    def _compute_remaining_quantity(self):
        for line in self:
            line.remaining_quantity = line.quantity - line.returned_quantity

    @api.depends("borrowing_id.return_date", "remaining_quantity", "returned_quantity")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for line in self:
            if line.state in ["cancelled"]:
                continue
            elif line.state == "draft":
                continue
            elif line.remaining_quantity == 0:
                line.state = "returned"
            elif line.returned_quantity > 0 and line.remaining_quantity > 0:
                line.state = "partially_returned"
            elif (
                line.borrowing_id.return_date
                and line.borrowing_id.return_date < today
                and line.remaining_quantity > 0
            ):
                line.state = "overdue"
            elif (
                line.state not in ["borrowed", "overdue"]
                and line.remaining_quantity > 0
            ):
                line.state = "borrowed"

    @api.onchange("document_id")
    def _onchange_document_id(self):
        if self.document_id:
            # Limit quantity to available quantity
            if hasattr(self.document_id, "available_quantity"):
                if self.quantity > self.document_id.available_quantity:
                    self.quantity = self.document_id.available_quantity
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

    @api.constrains("document_id", "quantity")
    def _check_available_quantity(self):
        for line in self:
            if line.document_id and hasattr(line.document_id, "available_quantity"):
                if (
                    line.borrowing_id.state == "draft"
                    and line.quantity > line.document_id.available_quantity
                ):
                    raise ValidationError(
                        _(
                            "Cannot borrow %d copies of '%s'. Only %d copies are available."
                        )
                        % (
                            line.quantity,
                            line.document_id.name,
                            line.document_id.available_quantity,
                        )
                    )

    def action_return(self, return_quantity=None):
        """Return the borrowed document (full or partial)"""
        for line in self:
            if line.state not in ["borrowed", "overdue", "partially_returned"]:
                raise UserError(
                    _(
                        "Only borrowed, overdue, or partially returned documents can be returned"
                    )
                )

            if return_quantity is None:
                return_quantity = line.remaining_quantity

            if return_quantity <= 0 or return_quantity > line.remaining_quantity:
                raise UserError(
                    _("Invalid return quantity. Must be between 1 and %d")
                    % line.remaining_quantity
                )

            new_returned_quantity = line.returned_quantity + return_quantity

            line.write(
                {
                    "returned_quantity": new_returned_quantity,
                }
            )

    def action_open_return_wizard(self):
        """Open the return wizard for this borrowing line"""
        self.ensure_one()
        
        if self.state not in ['borrowed', 'overdue', 'partially_returned']:
            raise UserError(
                _("Only borrowed, overdue, or partially returned documents can be returned")
            )
        
        if self.remaining_quantity <= 0:
            raise UserError(
                _("No remaining copies to return for this document")
            )
        
        return {
            'name': _('Return Document: %s') % self.document_id.name,
            'type': 'ir.actions.act_window',
            'res_model': 'document.return.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_borrowing_line_id': self.id,
                'default_return_quantity': min(1, self.remaining_quantity),
            },
        }

    def name_get(self):
        result = []
        for line in self:
            name = f"{line.document_id.name}"
            if line.quantity > 1:
                name += f" (Qty: {line.quantity})"
            result.append((line.id, name))
        return result


class DocumentReturnWizard(models.TransientModel):
    _name = "document.return.wizard"
    _description = "Document Return Wizard"

    borrowing_line_id = fields.Many2one(
        "document.borrowing.line",
        string="Borrowing Line",
        required=True,
        readonly=True,
    )

    document_id = fields.Many2one(
        related="borrowing_line_id.document_id",
        string="Document",
        readonly=True,
    )

    borrowed_quantity = fields.Integer(
        related="borrowing_line_id.quantity",
        string="Borrowed Quantity",
        readonly=True,
    )

    returned_quantity = fields.Integer(
        related="borrowing_line_id.returned_quantity",
        string="Already Returned",
        readonly=True,
    )

    remaining_quantity = fields.Integer(
        related="borrowing_line_id.remaining_quantity",
        string="Remaining Quantity",
        readonly=True,
    )

    return_quantity = fields.Integer(
        string="Quantity to Return",
        required=True,
        default=1,
        help="Number of copies to return"
    )

    return_all = fields.Boolean(
        string="Return All",
        default=False,
        help="Check this to return all remaining copies"
    )

    notes = fields.Text(
        string="Return Notes",
        help="Optional notes about the return"
    )

    @api.onchange('return_all')
    def _onchange_return_all(self):
        if self.return_all:
            self.return_quantity = self.remaining_quantity
        else:
            self.return_quantity = 1

    @api.constrains('return_quantity')
    def _check_return_quantity(self):
        for wizard in self:
            if wizard.return_quantity <= 0:
                raise ValidationError(_("Return quantity must be greater than 0"))
            if wizard.return_quantity > wizard.remaining_quantity:
                raise ValidationError(
                    _("Cannot return more copies than remaining (%d)")
                    % wizard.remaining_quantity
                )

    def action_return_documents(self):
        """Process the return with the specified quantity"""
        self.ensure_one()
        
        if self.return_quantity <= 0 or self.return_quantity > self.remaining_quantity:
            raise ValidationError(
                _("Invalid return quantity. Must be between 1 and %d")
                % self.remaining_quantity
            )

        # Call the existing return method on the borrowing line
        self.borrowing_line_id.action_return(self.return_quantity)

        # If there are notes, add them to the borrowing record
        if self.notes:
            self.borrowing_line_id.borrowing_id.message_post(
                body=_("Document '%s' - %d copies returned. Notes: %s") % (
                    self.document_id.name,
                    self.return_quantity,
                    self.notes
                )
            )

        return {'type': 'ir.actions.act_window_close'}