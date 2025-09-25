import base64
import csv
import logging
from datetime import datetime, timedelta
from io import BytesIO

import qrcode

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class DocumentBox(models.Model):
    _name = "document.box"
    _description = "Document Storage Box"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc"

    name = fields.Char(
        string="Box Name",
        required=True,
        tracking=True,
        help="Name or identifier of the box",
    )

    code = fields.Char(
        string="Box Code",
        required=True,
        tracking=True,
        help="Unique code for the box",
    )

    shelf_id = fields.Many2one(
        "document.shelf",
        string="Shelf",
        required=True,
        tracking=True,
        ondelete="cascade",
        help="Shelf where this box is placed",
    )

    warehouse_id = fields.Many2one(
        "document.warehouse",
        string="Warehouse",
        related="shelf_id.warehouse_id",
        store=True,
        tracking=True,
        help="Warehouse of the shelf",
    )

    description = fields.Text(
        string="Description",
        help="Description of the box contents",
    )

    capacity = fields.Integer(
        string="Document Capacity",
        default=50,
        help="Maximum number of documents this box can hold",
    )

    # Enhanced box status and organization
    box_status = fields.Selection([
        ('active', 'Active'),
        ('archived', 'Archived'),
        ('full', 'Full'),
    ], string='Box Status', default='active', tracking=True)

    primary_document_type = fields.Selection([
        ('legal', 'Legal Document'),
        ('employment_agreement', 'Employment Agreement'),
        ('business_contract', 'Business Contract'),
        ('financial_report', 'Financial Report'),
        ('meeting_minutes', 'Meeting Minutes'),
        ('degree_letter', 'Decree Letter'),
        ('mixed', 'Mixed Types'),
        ('other', 'Other'),
    ], string='Primary Document Type', help='Primary type of documents in this box')

    organization_method = fields.Selection([
        ('type', 'By Document Type'),
        ('customer', 'By Customer'),
        ('date', 'By Date'),
        ('alphabetical', 'Alphabetical'),
        ('manual', 'Manual Organization'),
    ], string='Organization Method', default='manual')

    last_organized_date = fields.Datetime(
        string='Last Organized', 
        help='When the box was last organized'
    )

    # Physical characteristics
    box_color = fields.Selection([
        ('red', 'Red'),
        ('blue', 'Blue'), 
        ('green', 'Green'),
        ('yellow', 'Yellow'),
        ('black', 'Black'),
        ('white', 'White'),
        ('gray', 'Gray'),
    ], string='Box Color', help='Physical color of the box for identification')

    box_size = fields.Selection([
        ('small', 'Small (A4)'),
        ('medium', 'Medium (A3)'), 
        ('large', 'Large (Legal)'),
        ('extra_large', 'Extra Large'),
    ], string='Box Size', default='medium')

    # Enhanced capacity management
    weight_limit = fields.Float(string='Weight Limit (kg)', default=10.0)
    current_weight = fields.Float(
        string='Current Weight (kg)', 
        compute='_compute_current_weight',
        help='Estimated current weight based on documents'
    )

    utilization_percentage = fields.Float(
        string='Utilization %',
        compute='_compute_utilization_percentage',
        store=True,
        help='Percentage of box capacity being used'
    )

    # Access control and security
    access_level = fields.Selection([
        ('public', 'Public Access'),
        ('restricted', 'Restricted Access'),
        ('confidential', 'Confidential'),
        ('top_secret', 'Top Secret'),
    ], string='Access Level', default='public')

    authorized_user_ids = fields.Many2many(
        'res.users',
        'document_box_authorized_users_rel',
        'box_id', 'user_id',
        string='Authorized Users',
        help='Users authorized to access this box'
    )

    # Box location tracking
    location_notes = fields.Text(
        string='Location Notes',
        help='Detailed notes about box location within shelf'
    )

    barcode = fields.Char(string='Barcode', help='Physical barcode on the box')

    document_ids = fields.One2many(
        "document.document",
        "box_id",
        string="Documents",
        domain=[
            ("state", "in", ["available", "partially_borrowed", "fully_borrowed"])
        ],
        help="Documents in this box",
    )

    document_count = fields.Integer(
        string="Document Count",
        compute="_compute_document_count",
        help="Number of documents in this box",
    )

    available_space = fields.Integer(
        string="Available Space",
        compute="_compute_available_space",
        store=True,
        help="Number of additional documents this box can hold",
    )

    is_full = fields.Boolean(
        string="Is Full",
        compute="_compute_is_full",
        store=True,
        help="Whether the box is at capacity",
    )

    qr_code = fields.Binary(
        string="QR Code",
        compute="_compute_qr_code",
        store=False,
        help="Scan untuk lihat daftar dokumen di box ini",
    )

    # Document organization within box
    document_positions = fields.One2many(
        'document.box.position',
        'box_id',
        string='Document Positions',
        help='Specific positions of documents within the box'
    )

    _sql_constraints = [
        ("code_unique", "UNIQUE(code)", "Box code must be unique!"),
        (
            "capacity_positive",
            "CHECK(capacity >= 0)",
            "Box capacity must be non-negative!",
        ),
    ]

    # Compute methods
    @api.depends("document_ids")
    def _compute_document_count(self):
        for box in self:
            box.document_count = sum(box.document_ids.mapped("available_quantity"))

    def write(self, vals):
        res = super().write(vals)
        self.mapped("shelf_id")._compute_qr_code()
        return res
    
    def create(self, vals):
        record = super().create(vals)
        record.shelf_id._compute_qr_code()
        return record
    
    def unlink(self):
        shelves = self.mapped("shelf_id")
        res = super().unlink()
        shelves._compute_qr_code()
        return res

    @api.depends("document_count", "capacity")
    def _compute_available_space(self):
        for box in self:
            box.available_space = max(0, box.capacity - box.document_count)

    @api.depends("document_count", "capacity")
    def _compute_is_full(self):
        for box in self:
            box.is_full = box.document_count >= box.capacity

    @api.depends('document_ids', 'document_ids.description')
    def _compute_current_weight(self):
        """Estimate current weight based on number of documents"""
        for box in self:
            # Rough estimate: 5g per page, assuming average 10 pages per document
            document_count = sum(box.document_ids.mapped('available_quantity'))
            box.current_weight = document_count * 0.05  # 50g per document average

    @api.depends('document_count', 'capacity')
    def _compute_utilization_percentage(self):
        for box in self:
            if box.capacity > 0:
                box.utilization_percentage = (box.document_count / box.capacity) * 1
            else:
                box.utilization_percentage = 0

    @api.depends("document_ids", "document_ids.name", "document_ids.code")
    def _compute_qr_code(self):
        for box in self:
            if not box.code:
                box.qr_code = False
                continue
    
            # Buat daftar dokumen
            if box.document_ids:
                doc_list = "\n".join(["- [%s] %s" % (doc.code, doc.name) for doc in box.document_ids])
            else:
                doc_list = "(Box kosong, tidak ada dokumen)"
    
            qr_text = f"Box: {box.code}\nDokumen:\n{doc_list}"
    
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
            box.qr_code = base64.b64encode(buffer.getvalue())

    # Business logic methods
    def name_get(self):
        result = []
        for box in self:
            name = f"[{box.shelf_id.code}/{box.shelf_id.warehouse_id.code}] {box.name} ({box.code})"
            result.append((box.id, name))
        return result

    @api.model
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        args = args or []
        if name:
            boxes = self.search(
                [
                    "|",
                    "|",
                    "|",
                    ("name", operator, name),
                    ("code", operator, name),
                    ("shelf_id.name", operator, name),
                    ("warehouse_id.name", operator, name),
                ]
                + args,
                limit=limit,
            )
        else:
            boxes = self.search(args, limit=limit)
        return boxes.name_get()

    @api.constrains("document_ids", "capacity")
    def _check_capacity(self):
        for box in self:
            if len(box.document_ids) > box.capacity:
                raise ValidationError(
                    f"Box {box.name} cannot hold more than {box.capacity} documents. "
                    f"Currently has {len(box.document_ids)} documents."
                )

    def action_view_documents(self):
        """View all documents in this box"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Documents in Box",
            "res_model": "document.document",
            "view_mode": "list,form",
            "domain": [
                ("box_id", "=", self.id),
                ("state", "in", ["available", "partially_borrowed", "fully_borrowed"]),
            ],
            "context": {"default_box_id": self.id},
        }

    # Enhanced organization methods
    def action_organize_documents(self):
        """Open wizard to organize documents in this box"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Organize Box Contents'),
            'res_model': 'document.box.organization.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_type': 'move_to_box',
                'default_source_box_id': self.id,
                'default_document_ids': [(6, 0, self.document_ids.ids)],
            }
        }

    def action_optimize_box(self):
        """Optimize this specific box"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Optimize Box'),
            'res_model': 'document.box.organization.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_type': 'optimize_boxes',
                'default_target_warehouse_id': self.warehouse_id.id,
            }
        }

    def action_archive_box(self):
        """Archive the box"""
        self.ensure_one()
        if self.document_count > 0:
            raise UserError(_('Cannot archive box with documents. Please move documents first.'))
        
        self.box_status = 'archived'
        return self._show_notification(_('Box Archived'), _('Box has been archived.'))

    def action_bulk_move_documents(self):
        """Move all documents to another box"""
        self.ensure_one()
        if not self.document_ids:
            raise UserError(_('No documents to move.'))
        
        return {
            'type': 'ir.actions.act_window',
            'name': _('Move All Documents'),
            'res_model': 'document.box.organization.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_type': 'move_to_box',
                'default_document_ids': [(6, 0, self.document_ids.ids)],
                'default_source_box_id': self.id,
            }
        }

    # Utility methods
    def _check_access_permission(self, user=None):
        """Check if user has permission to access this box"""
        if not user:
            user = self.env.user
        
        if self.access_level == 'public':
            return True
        elif self.access_level in ['restricted', 'confidential', 'top_secret']:
            return user in self.authorized_user_ids or user.has_group('base.group_system')
        
        return False

    def _analyze_box_contents(self):
        """Analyze box contents for optimization"""
        self.ensure_one()
        
        documents = self.document_ids
        analysis = {
            'total_documents': len(documents),
            'document_types': {},
            'customers': {},
            'date_ranges': {},
            'utilization': self.utilization_percentage,
            'issues': []
        }
        
        # Analyze document types
        for doc in documents:
            doc_type = doc.document_type
            if doc_type not in analysis['document_types']:
                analysis['document_types'][doc_type] = 0
            analysis['document_types'][doc_type] += doc.available_quantity
        
        # Analyze customers
        for doc in documents:
            customer = doc.customer_id.name or 'Unknown'
            if customer not in analysis['customers']:
                analysis['customers'][customer] = 0
            analysis['customers'][customer] += doc.available_quantity
        
        # Identify issues
        if len(analysis['document_types']) > 3:
            analysis['issues'].append('Mixed document types - consider separating')
        
        if len(analysis['customers']) > 5:
            analysis['issues'].append('Too many customers - consider customer-specific boxes')
        
        if analysis['utilization'] < 30:
            analysis['issues'].append('Low utilization - consider consolidating')
        elif analysis['utilization'] > 90:
            analysis['issues'].append('High utilization - consider splitting')
        
        return analysis

    def _generate_organization_suggestions(self, analysis):
        """Generate organization suggestions based on analysis"""
        suggestions = []
        
        if len(analysis['document_types']) > 1:
            primary_type = max(analysis['document_types'], key=analysis['document_types'].get)
            suggestions.append({
                'type': 'organize_by_type',
                'title': _('Organize by Document Type'),
                'description': _('Primary type: %s (%d documents)') % (
                    primary_type, analysis['document_types'][primary_type]
                ),
                'priority': 'medium'
            })
        
        if analysis['utilization'] < 30:
            suggestions.append({
                'type': 'consolidate',
                'title': _('Consolidate Box Contents'),
                'description': _('Box is only %d%% utilized - merge with similar boxes') % analysis['utilization'],
                'priority': 'high'
            })
        elif analysis['utilization'] > 90:
            suggestions.append({
                'type': 'split',
                'title': _('Split Box Contents'),
                'description': _('Box is %d%% full - create additional boxes') % analysis['utilization'],
                'priority': 'high'
            })
        
        return suggestions

    def _show_notification(self, title, message, type='info'):
        """Helper method to show notifications"""
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': title,
                'message': message,
                'type': type,
            },
        }

    @api.model 
    def _send_utilization_alerts(self):
        """Send alerts for boxes with poor utilization"""
        # Find underutilized boxes
        underutilized = self.search([
            ('utilization_percentage', '<', 25),
            ('document_count', '>', 0),
            ('box_status', '=', 'active')
        ])
        
        # Find overutilized boxes
        overutilized = self.search([
            ('utilization_percentage', '>', 95),
            ('box_status', '=', 'active')
        ])
        
        if underutilized or overutilized:
            # Send email notification to system administrators
            users = self.env.ref('base.group_system').users
            for user in users:
                if underutilized:
                    self._send_utilization_notification(
                        user, 'underutilized', underutilized
                    )
                if overutilized:
                    self._send_utilization_notification(
                        user, 'overutilized', overutilized
                    )

    def _send_utilization_notification(self, user, alert_type, boxes):
        """Send utilization notification email"""
        template_id = False
        if alert_type == 'underutilized':
            template_id = self.env.ref(
                'document_management.email_template_box_underutilized',
                raise_if_not_found=False
            )
        elif alert_type == 'overutilized':
            template_id = self.env.ref(
                'document_management.email_template_box_overutilized',
                raise_if_not_found=False
            )
        
        if template_id:
            for box in boxes:
                template_id.send_mail(
                    box.id,
                    force_send=True,
                    email_values={'email_to': user.email}
                )

    @api.model
    def get_low_utilization_boxes(self):
        """Get boxes with low utilization for optimization"""
        return self.search([
            ('utilization_percentage', '<', 30),
            ('document_count', '>', 0),
            ('box_status', '=', 'active')
        ])

    @api.model
    def get_overloaded_boxes(self):
        """Get boxes that are over capacity"""
        return self.search([
            ('utilization_percentage', '>', 100),
            ('box_status', '=', 'active')
        ])
        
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
            'url': f'/web/content/document.box/{self.id}/qr_code/{filename}?download=true',
            'target': 'self',
        }

class DocumentBoxSmartOrganizeWizard(models.TransientModel):
    """Wizard for smart organization suggestions"""
    _name = 'document.box.smart.organize.wizard'
    _description = 'Smart Box Organization Wizard'

    box_id = fields.Many2one('document.box', string='Box', required=True)
    suggestions = fields.Text(string='Suggestions', readonly=True)
    selected_action = fields.Selection([
        ('organize_by_type', 'Organize by Document Type'),
        ('organize_by_customer', 'Organize by Customer'),
        ('consolidate', 'Consolidate with Other Boxes'),
        ('split', 'Split into Multiple Boxes'),
        ('do_nothing', 'Keep Current Organization'),
    ], string='Action to Take', required=True, default='do_nothing')
    
    target_box_ids = fields.Many2many(
        'document.box',
        string='Target Boxes',
        help='Boxes to consolidate with or split into'
    )

    def action_execute_suggestion(self):
        """Execute the selected organization suggestion"""
        if self.selected_action == 'organize_by_type':
            return self._organize_by_type()
        elif self.selected_action == 'organize_by_customer':
            return self._organize_by_customer()
        elif self.selected_action == 'consolidate':
            return self._consolidate_boxes()
        elif self.selected_action == 'split':
            return self._split_box()
        else:
            return {'type': 'ir.actions.act_window_close'}

    def _organize_by_type(self):
        """Organize documents by type"""
        # Implementation would create organization wizard
        return {
            'type': 'ir.actions.act_window',
            'name': _('Organize by Type'),
            'res_model': 'document.box.organization.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_type': 'auto_organize',
                'default_organize_by': 'document_type',
                'default_document_ids': [(6, 0, self.box_id.document_ids.ids)],
            }
        }

    def _organize_by_customer(self):
        """Organize documents by customer"""
        return {
            'type': 'ir.actions.act_window',
            'name': _('Organize by Customer'),
            'res_model': 'document.box.organization.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_type': 'auto_organize',
                'default_organize_by': 'customer',
                'default_document_ids': [(6, 0, self.box_id.document_ids.ids)],
            }
        }

    def _consolidate_boxes(self):
        """Consolidate with other boxes"""
        # Find similar boxes for consolidation
        similar_boxes = self.env['document.box'].search([
            ('id', '!=', self.box_id.id),
            ('shelf_id', '=', self.box_id.shelf_id.id),
            ('utilization_percentage', '<', 70),
            ('available_space', '>=', self.box_id.document_count)
        ], limit=5)
        
        return {
            'type': 'ir.actions.act_window',
            'name': _('Consolidate Boxes'),
            'res_model': 'document.box.organization.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_type': 'move_to_box',
                'default_source_box_id': self.box_id.id,
                'default_document_ids': [(6, 0, self.box_id.document_ids.ids)],
            }
        }

    def _split_box(self):
        """Split box into multiple boxes"""
        return {
            'type': 'ir.actions.act_window',
            'name': _('Split Box Contents'),
            'res_model': 'document.box.organization.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_type': 'create_box_with_docs',
                'default_document_ids': [(6, 0, self.box_id.document_ids.ids[:len(self.box_id.document_ids)//2])],
                'default_target_shelf_id': self.box_id.shelf_id.id,
            }
        }
