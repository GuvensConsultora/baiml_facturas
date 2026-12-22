from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    # Se completa sola en los comprobantes de venta en borrador: la del pedido
    # (sale.order._prepare_invoice) o, si no viene de un pedido, la del cliente.
    # Queda editable, y no cambia ningún precio hasta usar el botón.
    pricelist_id = fields.Many2one(
        'product.pricelist',
        string='Lista de precios',
        compute='_compute_pricelist_id',
        store=True,
        readonly=False,
        domain="[('currency_id', '=', currency_id)]",
    )

    @api.depends('partner_id', 'company_id', 'currency_id', 'move_type')
    def _compute_pricelist_id(self):
        for move in self:
            # Publicada: conserva la que tiene. Si se creó y publicó de corrido,
            # el cálculo llega recién acá y todavía está vacía: se completa.
            if move.state != 'draft' and move.pricelist_id:
                move.pricelist_id = move.pricelist_id
                continue
            pricelist = self.env['product.pricelist']
            if move.move_type in ('out_invoice', 'out_refund') and move.partner_id:
                pricelist = move.partner_id.with_company(move.company_id).property_product_pricelist
            # El campo sólo admite listas en la moneda del comprobante.
            move.pricelist_id = pricelist if pricelist.currency_id == move.currency_id else False

    def action_apply_pricelist(self):
        for move in self:
            if not move.pricelist_id or move.state != 'draft':
                continue
            for line in move.invoice_line_ids.filtered(
                lambda l: l.display_type == 'product' and l.product_id
            ):
                price, rule_id = move.pricelist_id._get_product_price_rule(
                    line.product_id,
                    line.quantity or 1.0,
                    currency=move.currency_id,
                    uom=line.product_uom_id,
                    date=move.invoice_date or fields.Date.today(),
                )
                # Descuento, flete y demás conceptos que la lista no cotiza llevan
                # precio cargado a mano: recalcularlos los dejaba en $0.
                if move.currency_id.is_zero(price) or (
                    not rule_id and line.product_id.type == 'service'
                ):
                    continue
                line.price_unit = price
