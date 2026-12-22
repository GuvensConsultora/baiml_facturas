from odoo import models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        if self.pricelist_id:
            vals['pricelist_id'] = self.pricelist_id.id
        return vals
