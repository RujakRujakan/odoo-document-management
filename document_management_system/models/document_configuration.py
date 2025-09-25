from odoo import models, fields, api


class DocumentConfiguration(models.TransientModel):
    _name = "document.configuration"
    _description = "Document Configuration"
    _inherit = "res.config.settings"

    central_warehouse_id = fields.Many2one(
        "document.warehouse",
        string="Central Warehouse",
        help="Default warehouse for new documents",
        config_parameter="document.central_warehouse_id",
    )

    @api.model
    def get_values(self):
        res = super(DocumentConfiguration, self).get_values()
        central_warehouse_id = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("document.central_warehouse_id", default=False)
        )
        if central_warehouse_id:
            res.update(central_warehouse_id=int(central_warehouse_id))
        return res

    def set_values(self):
        super(DocumentConfiguration, self).set_values()
        self.env["ir.config_parameter"].sudo().set_param(
            "document.central_warehouse_id",
            self.central_warehouse_id.id if self.central_warehouse_id else False,
        )

    @api.model
    def get_central_warehouse(self):
        """Helper method to get the central warehouse"""
        central_warehouse_id = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("document.central_warehouse_id", default=False)
        )
        if central_warehouse_id:
            return self.env["document.warehouse"].browse(int(central_warehouse_id))
        return self.env["document.warehouse"]
