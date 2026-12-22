from lxml import html

from odoo import Command
from odoo.tests import tagged

from odoo.addons.l10n_ar.tests.common import TestArCommon


@tagged('post_install', '-at_install')
class TestDecimalesImpresos(TestArCommon):
    """Con las precisiones en 6 (como en BAIML), los documentos imprimen 2."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids += (
            cls.env.ref('sales_team.group_sale_manager') + cls.env.ref('uom.group_uom')
        )
        cls.precisiones = cls.env['decimal.precision'].search(
            [('name', 'in', ('Product Unit', 'Product Price'))])
        cls.precisiones.digits = 6
        cls.faro = cls.env['product.product'].create({
            'name': 'Faro', 'type': 'consu', 'list_price': 5867.7696, 'invoice_policy': 'order',
        })
        cls.order = cls.env['sale.order'].create({
            'partner_id': cls.res_partner_adhoc.id,
            'order_line': [
                Command.create({'product_id': cls.faro.id, 'product_uom_qty': 20, 'price_unit': 5867.7696}),
                Command.create({'product_id': cls.faro.id, 'product_uom_qty': 2, 'price_unit': 10,
                                'product_uom_id': cls.env.ref('uom.product_uom_dozen').id}),
            ],
        })

    def _celdas(self, informe, registro, *nombres):
        cuerpo = self.env['ir.actions.report']._render_qweb_html(informe, registro.ids)[0]
        arbol = html.fromstring(cuerpo)
        return [
            ' '.join(td.text_content().split())
            for nombre in nombres for td in arbol.xpath(f"//td[@name='{nombre}']")
        ]

    def _controlar(self, celdas, cantidad, precio):
        texto = ' | '.join(celdas)
        self.assertIn(cantidad, texto)
        self.assertIn(precio, texto)
        self.assertIn('24.00', texto)           # 2 docenas, en unidades
        self.assertNotIn('0000', texto)
        self.assertNotIn('7696', texto)

    def test_cotizacion(self):
        self._controlar(self._celdas('sale.report_saleorder', self.order,
                                     'td_product_quantity', 'td_product_priceunit'), '20.00', '5,867.77')

    def test_factura_y_nota_de_credito(self):
        self.order.action_confirm()
        factura = self.order._create_invoices()
        importes = factura.invoice_line_ids.mapped('price_subtotal')
        factura.action_post()
        reversion = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=factura.ids,
        ).create({'journal_id': factura.journal_id.id})
        reversion.refund_moves()
        self.assertEqual(reversion.new_move_ids.move_type, 'out_refund')
        for move in (factura, reversion.new_move_ids):
            self._controlar(self._celdas('account.report_invoice', move,
                                         'td_quantity', 'td_price_unit'), '20.00', '5,867.77')
        # Se imprime distinto, pero no se modifica ningún valor.
        self.assertEqual(factura.invoice_line_ids[0].price_unit, 5867.7696)
        self.assertEqual(factura.invoice_line_ids.mapped('price_subtotal'), importes)
        self.assertEqual(set(self.precisiones.mapped('digits')), {6})
