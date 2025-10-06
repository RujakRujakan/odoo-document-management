from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class DocumentBoxOrganizationWizard(models.TransientModel):
    _name = "document.box.organization.wizard"
    _description = "Document Box Organization Wizard"

    action_type = fields.Selection([
        ('move_to_box', 'Move Documents to Box'),
        ('create_box_with_docs', 'Create New Box with Documents'),
    ], string="Action", required=True, default='move_to_box')

    # Source and target selections
    document_ids = fields.Many2many(
        'document.document', 
        string='Documents to Organize',
    )
    
    source_warehouse_id = fields.Many2one('document.warehouse', string='Source Warehouse')
    source_box_id = fields.Many2one('document.box', string='Source Box')
    target_box_id = fields.Many2one('document.box', string='Target Box')
    target_shelf_id = fields.Many2one('document.shelf', string='Target Shelf')

    # New box creation - Basic fields
    new_box_name = fields.Char(string='New Box Name')
    new_box_code = fields.Char(string='New Box Code')
    new_box_capacity = fields.Integer(string='Box Capacity', default=50)
    new_box_description = fields.Text(string='Description')

    # New box creation - Enhanced fields
    box_status = fields.Selection([
        ('active', 'Active'),
        ('archived', 'Archived'),
        ('full', 'Full'),
    ], string='Box Status', default='active')

    primary_document_type = fields.Selection([
        ('legal', 'Legal Document'),
        ('employment_agreement', 'Employment Agreement'),
        ('business_contract', 'Business Contract'),
        ('financial_report', 'Financial Report'),
        ('meeting_minutes', 'Meeting Minutes'),
        ('degree_letter', 'Decree Letter'),
        ('mixed', 'Mixed Types'),
        ('other', 'Other'),
    ], string='Primary Document Type')

    organization_method = fields.Selection([
        ('type', 'By Document Type'),
        ('customer', 'By Customer'),
        ('date', 'By Date'),
        ('alphabetical', 'Alphabetical'),
        ('manual', 'Manual Organization'),
    ], string='Organization Method', default='manual')

    # Physical characteristics
    box_color = fields.Selection([
        ('red', 'Red'),
        ('blue', 'Blue'), 
        ('green', 'Green'),
        ('yellow', 'Yellow'),
        ('black', 'Black'),
        ('white', 'White'),
        ('gray', 'Gray'),
    ], string='Box Color')

    box_size = fields.Selection([
        ('small', 'Small (A4)'),
        ('medium', 'Medium (A3)'), 
        ('large', 'Large (Legal)'),
        ('extra_large', 'Extra Large'),
    ], string='Box Size', default='medium')

    weight_limit = fields.Float(string='Weight Limit (kg)', default=10.0)

    # Access control
    access_level = fields.Selection([
        ('public', 'Public Access'),
        ('restricted', 'Restricted Access'),
        ('confidential', 'Confidential'),
        ('top_secret', 'Top Secret'),
    ], string='Access Level', default='public')

    authorized_user_ids = fields.Many2many(
        'res.users',
        'doc_box_org_wizard_users_rel',
        'wizard_id', 'user_id',
        string='Authorized Users'
    )

    location_notes = fields.Text(string='Location Notes')
    barcode = fields.Char(string='Barcode')

    # Summary information
    selected_document_count = fields.Integer(
        string='Selected Documents',
        compute='_compute_document_summary'
    )
    available_space_target = fields.Integer(
        string='Available Space in Target Box',
        compute='_compute_target_box_info'
    )
    
    @api.depends('document_ids')
    def _compute_document_summary(self):
        for wizard in self:
            wizard.selected_document_count = len(wizard.document_ids)

    @api.depends('target_box_id')
    def _compute_target_box_info(self):
        for wizard in self:
            if wizard.target_box_id:
                wizard.available_space_target = wizard.target_box_id.available_space
            else:
                wizard.available_space_target = 0

    @api.onchange('source_warehouse_id')
    def _onchange_source_warehouse(self):
        """Filter shelves and boxes when source warehouse changes"""
        if self.source_warehouse_id:
            shelf_domain = [('warehouse_id', '=', self.source_warehouse_id.id)]
            source_box_domain = [('warehouse_id', '=', self.source_warehouse_id.id)]
            target_box_domain = [('warehouse_id', '=', self.source_warehouse_id.id)]
            
            self.target_shelf_id = False
            self.source_box_id = False
            self.target_box_id = False
            self.document_ids = False
            
            return {
                'domain': {
                    'target_shelf_id': shelf_domain,
                    'source_box_id': source_box_domain,
                    'target_box_id': target_box_domain,
                }
            }
        else:
            return {
                'domain': {
                    'target_shelf_id': [],
                    'source_box_id': [],
                    'target_box_id': [],
                }
            }

    @api.onchange('target_shelf_id')
    def _onchange_target_shelf(self):
        """Filter target boxes when shelf changes"""
        if self.target_shelf_id:
            target_box_domain = [('shelf_id', '=', self.target_shelf_id.id)]
            self.target_box_id = False
            return {'domain': {'target_box_id': target_box_domain}}
        elif self.source_warehouse_id:
            return {'domain': {'target_box_id': [('warehouse_id', '=', self.source_warehouse_id.id)]}}
        else:
            return {'domain': {'target_box_id': []}}

    @api.onchange('source_box_id')
    def _onchange_source_box(self):
        """Filter documents when source box changes"""
        if self.source_box_id:
            if not self.source_warehouse_id:
                self.source_warehouse_id = self.source_box_id.warehouse_id
            
            document_domain = [('box_id', '=', self.source_box_id.id)]
            return {'domain': {'document_ids': document_domain}}
        elif self.source_warehouse_id:
            return {'domain': {'document_ids': [
                ('current_warehouse_id', '=', self.source_warehouse_id.id),
                ('state', 'in', ['available', 'partially_borrowed'])
            ]}}
        else:
            return {'domain': {'document_ids': [('state', 'in', ['available', 'partially_borrowed'])]}}

    def action_execute(self):
        """Execute the selected organization action"""
        if self.action_type == 'move_to_box':
            return self._move_documents_to_box()
        elif self.action_type == 'create_box_with_docs':
            return self._create_box_with_documents()

    def _move_documents_to_box(self):
        """Move selected documents to target box"""
        if not self.document_ids:
            raise UserError(_('Please select documents to move.'))
        if not self.target_box_id:
            raise UserError(_('Please select a target box.'))

        total_documents = sum(self.document_ids.mapped('available_quantity'))
        if total_documents > self.target_box_id.available_space:
            raise ValidationError(
                _('Target box has insufficient space. Required: %d, Available: %d') % 
                (total_documents, self.target_box_id.available_space)
            )

        for document in self.document_ids:
            document.write({
                'box_id': self.target_box_id.id,
                'shelf_id': self.target_box_id.shelf_id.id,
                'current_warehouse_id': self.target_box_id.warehouse_id.id,
            })

        return self._show_success_message(
            _('Successfully moved %d documents to box %s') % 
            (len(self.document_ids), self.target_box_id.name)
        )

    def _create_box_with_documents(self):
        """Create new box and move documents to it"""
        if not self.new_box_name or not self.new_box_code:
            raise UserError(_('Please provide box name and code.'))
        if not self.target_shelf_id:
            raise UserError(_('Please select target shelf.'))
        if not self.document_ids:
            raise UserError(_('Please select documents to organize.'))

        existing_box = self.env['document.box'].search([('code', '=', self.new_box_code)])
        if existing_box:
            raise ValidationError(_('Box code "%s" already exists.') % self.new_box_code)

        # Prepare all box values
        box_vals = {
            'name': self.new_box_name,
            'code': self.new_box_code,
            'shelf_id': self.target_shelf_id.id,
            'capacity': self.new_box_capacity,
            'description': self.new_box_description,
            'box_status': self.box_status,
            'primary_document_type': self.primary_document_type,
            'organization_method': self.organization_method,
            'box_color': self.box_color,
            'box_size': self.box_size,
            'weight_limit': self.weight_limit,
            'access_level': self.access_level,
            'location_notes': self.location_notes,
            'barcode': self.barcode,
        }
        
        # Add authorized users if access level is restricted
        if self.access_level != 'public' and self.authorized_user_ids:
            box_vals['authorized_user_ids'] = [(6, 0, self.authorized_user_ids.ids)]

        # Create new box
        new_box = self.env['document.box'].create(box_vals)

        # Check capacity
        total_documents = sum(self.document_ids.mapped('available_quantity'))
        if total_documents > self.new_box_capacity:
            raise ValidationError(
                _('Box capacity insufficient. Required: %d, Capacity: %d') % 
                (total_documents, self.new_box_capacity)
            )

        # Move documents to new box
        for document in self.document_ids:
            document.write({
                'box_id': new_box.id,
                'shelf_id': new_box.shelf_id.id,
                'current_warehouse_id': new_box.warehouse_id.id,
            })

        return {
            'type': 'ir.actions.act_window',
            'name': _('New Box Created'),
            'res_model': 'document.box',
            'view_mode': 'form',
            'res_id': new_box.id,
            'target': 'current',
        }

    def _show_success_message(self, message):
        """Show success notification"""
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Success'),
                'message': message,
                'type': 'success',
                'sticky': False,
            },
        }
