from odoo import models, fields, api, _


class DocumentWarehouse(models.Model):
    _name = "document.warehouse"
    _description = "Document storage warehouse"
    _order = "create_date desc"

    name = fields.Char(
        string="Warehouse Name",
        required=True,
        help="Name of the document storage warehouse",
    )

    code = fields.Char(
        string="Warehouse Code", required=True, help="Unique code for the warehouse"
    )

    description = fields.Text(string="Description", help="Description of the warehouse")

    address = fields.Text(string="Address", help="Physical address of the warehouse")

    responsible_user_id = fields.Many2one(
        "res.users",
        string="Responsible User",
        help="User responsible for this warehouse",
    )

    is_central_warehouse = fields.Boolean(
        string="Central Warehouse",
        compute="_compute_is_central_warehouse",
        help="Whether this warehouse is set as the central default warehouse",
    )

    # Enhanced fields for shelf management
    shelf_ids = fields.One2many(
        "document.shelf",
        "warehouse_id",
        string="Shelves",
        help="Shelves in this warehouse",
    )

    shelf_count = fields.Integer(
        string="Shelf Count",
        compute="_compute_shelf_count",
        help="Number of shelves in this warehouse",
    )

    box_count = fields.Integer(
        string="Box Count",
        compute="_compute_box_count",
        help="Total number of boxes in this warehouse",
    )

    document_count = fields.Integer(
        string="Document Count",
        compute="_compute_document_count",
        help="Total number of documents in this warehouse",
    )

    document_ids = fields.One2many(
        "document.document",
        "current_warehouse_id",
        string="Documents",
        help="Documents currently in this warehouse",
    )

    _sql_constraints = [
        ("code_unique", "UNIQUE(code)", "Warehouse code must be unique!"),
    ]

    @api.depends("shelf_ids")
    def _compute_shelf_count(self):
        for warehouse in self:
            warehouse.shelf_count = len(warehouse.shelf_ids)

    @api.depends("shelf_ids", "shelf_ids.box_count")
    def _compute_box_count(self):
        for warehouse in self:
            warehouse.box_count = sum(shelf.box_count for shelf in warehouse.shelf_ids)

    @api.depends("shelf_ids", "shelf_ids.document_count")
    def _compute_document_count(self):
        for warehouse in self:
            warehouse.document_count = sum(
                shelf.document_count for shelf in warehouse.shelf_ids
            )

    def _compute_is_central_warehouse(self):
        """Check if this warehouse is set as the central warehouse"""
        central_warehouse_id = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("document.central_warehouse_id", default=False)
        )
        for warehouse in self:
            warehouse.is_central_warehouse = (
                central_warehouse_id and int(central_warehouse_id) == warehouse.id
            )

    def action_set_as_central(self):
        """Set this warehouse as the central warehouse"""
        self.ensure_one()
        self.env["ir.config_parameter"].sudo().set_param(
            "document.central_warehouse_id", self.id
        )

        # Show notification
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Central Warehouse Updated"),
                "message": _(
                    '"%s" has been set as the central warehouse. New documents will default to this warehouse.'
                )
                % self.name,
                "type": "success",
                "sticky": False,
            },
        }

    def action_remove_as_central(self):
        """Remove this warehouse as the central warehouse"""
        self.ensure_one()
        self.env["ir.config_parameter"].sudo().set_param(
            "document.central_warehouse_id", False
        )

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Central Warehouse Removed"),
                "message": _('"%s" is no longer the central warehouse.') % self.name,
                "type": "info",
                "sticky": False,
            },
        }

    @api.model
    def get_central_warehouse(self):
        """Get the current central warehouse"""
        central_warehouse_id = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("document.central_warehouse_id", default=False)
        )
        if central_warehouse_id:
            return self.browse(int(central_warehouse_id))
        return self.env["document.warehouse"]

    def name_get(self):
        result = []
        for warehouse in self:
            name = f"[{warehouse.code}] {warehouse.name}"
            if warehouse.is_central_warehouse:
                name += " (Central)"
            result.append((warehouse.id, name))
        return result

    @api.model
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        args = args or []
        if name:
            warehouses = self.search(
                ["|", ("name", operator, name), ("code", operator, name)] + args,
                limit=limit,
            )
        else:
            warehouses = self.search(args, limit=limit)
        return warehouses.name_get()

    def action_view_shelves(self):
        """View all shelves in this warehouse"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Shelves in Warehouse",
            "res_model": "document.shelf",
            "view_mode": "list,form",
            "domain": [("warehouse_id", "=", self.id)],
            "context": {"default_warehouse_id": self.id},
        }

    def action_view_boxes(self):
        """View all boxes in this warehouse (across all shelves)"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Boxes in Warehouse",
            "res_model": "document.box",
            "view_mode": "list,form",
            "domain": [("shelf_id.warehouse_id", "=", self.id)],
            "context": {"default_warehouse_id": self.id},
        }

    def action_view_documents(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Documents in Warehouse",
            "res_model": "document.document",
            "view_mode": "list,form",
            "domain": [
                ("current_warehouse_id", "=", self.id),
                ("state", "=", "available"),
            ],
            "context": {"create": False},
        }

    def action_warehouse_dashboard(self):
        """Open warehouse dashboard view"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": f"Dashboard - {self.name}",
            "res_model": "document.warehouse",
            "view_mode": "form",
            "res_id": self.id,
            "view_id": self.env.ref("document_management.view_warehouse_dashboard").id,
            "target": "current",
        }
