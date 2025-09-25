from odoo import models, fields, api

class AccountInvoiceAction(models.Model):
    _name = 'account.move.extension'
    _description = 'Custom Invoice Proxy'
    _inherit = 'account.move'
    _table = 'account_move'
    _auto = False

    amount_total = fields.Float(
        string="Total",
        currency_field="currency_id",
        digits=(16, 0)
    )

    amount_residual = fields.Float(
        string="Not Paid",
        currency_field="currency_id",
        digits=(16, 0)
    )