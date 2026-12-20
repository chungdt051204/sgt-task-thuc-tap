from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    odoo2_partner_id = fields.Integer(
        string='Odoo 2 Partner ID',
        readonly=True,
        copy=False,
    )
    x_customer_code = fields.Char(string='Customer Code')
    x_lead_source_note = fields.Char(string='Lead Source Note')