from odoo import Command
from odoo.tests import Form, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestPricelistFactura(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref('base.group_user').implied_ids += cls.env.ref('product.group_product_pricelist')
        cls.env.user.group_ids += (
            cls.env.ref('sales_team.group_sale_manager') + cls.env.ref('uom.group_uom')
        )
        cls.currency = cls.company_data['currency']
        cls.categ = cls.env['product.category'].create({'name': 'Catálogo'})
        # Como en BAIML: la lista cotiza una categoría con un descuento.
        cls.mayorista = cls._lista('MAYORISTA', 20)
        cls.fabricante = cls._lista('FABRICANTE', 30)
        cls.exportacion = cls.env['product.pricelist'].create({
            'name': 'EXPORTACION', 'currency_id': cls.currency.id, 'company_id': cls.env.company.id,
        })
        Product = cls.env['product.product']
        cls.faro = Product.create({'name': 'Faro', 'type': 'consu', 'list_price': 100,
                                   'categ_id': cls.categ.id, 'invoice_policy': 'order'})
        cls.descuento = Product.create({'name': 'Descuento', 'type': 'service', 'list_price': 0,
                                        'invoice_policy': 'order'})
        cls.flete = Product.create({'name': 'Flete', 'type': 'service', 'list_price': 1})
        cls.cliente = cls.env['res.partner'].create({'name': 'Cliente'})
        cls.cliente.property_product_pricelist = cls.mayorista
        cls.otro = cls.env['res.partner'].create({'name': 'Otro'})
        cls.otro.property_product_pricelist = cls.fabricante

    @classmethod
    def _lista(cls, nombre, descuento):
        return cls.env['product.pricelist'].create({
            'name': nombre, 'currency_id': cls.currency.id, 'company_id': cls.env.company.id,
            'item_ids': [Command.create({
                'applied_on': '2_product_category', 'categ_id': cls.categ.id,
                'compute_price': 'formula', 'base': 'list_price', 'price_discount': descuento,
            })],
        })

    def _factura(self, move_type='out_invoice', lineas=None, **vals):
        return self.env['account.move'].create({
            'move_type': move_type, 'partner_id': self.cliente.id, 'invoice_date': '2026-12-22',
            'invoice_line_ids': [
                Command.create({'product_id': p.id, 'quantity': q, 'price_unit': u, 'tax_ids': []})
                for p, q, u in (lineas or [(self.faro, 1, 55)])
            ], **vals})

    def test_factura_directa_toma_la_del_cliente_sin_mover_precios(self):
        move = self._factura()
        self.assertEqual(move.pricelist_id, self.mayorista)
        self.assertEqual(move.invoice_line_ids.price_unit, 55)

    def test_pantalla_cambia_con_el_cliente(self):
        form = Form(self.env['account.move'].with_context(default_move_type='out_invoice'))
        form.partner_id = self.cliente
        self.assertEqual(form.pricelist_id, self.mayorista)
        form.partner_id = self.otro
        self.assertEqual(form.pricelist_id, self.fabricante)

    def test_elegida_a_mano_se_respeta(self):
        move = self._factura(pricelist_id=self.fabricante.id)
        self.assertEqual(move.pricelist_id, self.fabricante)
        move.invoice_line_ids.quantity = 3
        move.ref = 'x'
        self.assertEqual(move.pricelist_id, self.fabricante)

    def test_nota_de_credito_si_compra_no(self):
        self.assertEqual(self._factura('out_refund').pricelist_id, self.mayorista)
        self.assertFalse(self._factura('in_invoice').pricelist_id)

    def test_otra_moneda_queda_vacia(self):
        otra = self.setup_other_currency('EUR')
        self.assertFalse(self._factura(currency_id=otra.id).pricelist_id)

    def test_publicada_no_cambia(self):
        move = self._factura()
        move.action_post()
        self.cliente.property_product_pricelist = self.fabricante
        move.modified(['partner_id'])
        self.env.flush_all()
        self.assertEqual(move.pricelist_id, self.mayorista)

    def test_creada_y_publicada_de_corrido(self):
        move = self._factura()
        move.action_post()
        self.assertEqual(move.pricelist_id, self.mayorista)

    def test_desde_pedido_gana_la_del_pedido(self):
        order = self.env['sale.order'].create({
            'partner_id': self.cliente.id, 'pricelist_id': self.fabricante.id,
            'order_line': [Command.create({'product_id': self.faro.id, 'product_uom_qty': 2})],
        })
        order.action_confirm()
        move = order._create_invoices()
        self.assertEqual(move.pricelist_id, self.fabricante)
        self.assertEqual(move.invoice_line_ids.price_unit, 70)

    def test_boton_respeta_descuento_y_flete(self):
        move = self._factura(lineas=[(self.faro, 2, 55), (self.descuento, 1, -11), (self.flete, 1, 500)])
        move.action_apply_pricelist()
        self.assertEqual(move.invoice_line_ids.mapped('price_unit'), [80, -11, 500])

    def test_boton_lista_sin_reglas_usa_precio_de_ficha(self):
        move = self._factura(lineas=[(self.faro, 2, 55), (self.descuento, 1, -11)],
                             pricelist_id=self.exportacion.id)
        move.action_apply_pricelist()
        self.assertEqual(move.invoice_line_ids.mapped('price_unit'), [100, -11])

    def test_boton_por_docena(self):
        docena = self.env.ref('uom.product_uom_dozen')
        move = self._factura()
        move.invoice_line_ids.product_uom_id = docena
        move.action_apply_pricelist()
        self.assertEqual(move.invoice_line_ids.price_unit, 960)
