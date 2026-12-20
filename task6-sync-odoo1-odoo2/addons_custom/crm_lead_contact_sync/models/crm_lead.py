import logging
import xmlrpc.client
from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    x_customer_code = fields.Char(string='Customer Code')
    x_lead_source_note = fields.Char(string='Lead Source Note')

    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        if not self.env.context.get('skip_contact_sync'):
            for lead in leads:
                lead._sync_contact_odoo1_and_odoo2()
        return leads

    def write(self, vals):
        res = super().write(vals)
        watched_fields = {
            'name',
            'contact_name',
            'partner_name',
            'email_from',
            'phone',
            'partner_id',
            'x_customer_code',
            'x_lead_source_note',
        }
        if not self.env.context.get('skip_contact_sync') and (watched_fields & set(vals.keys())):
            for lead in self:
                lead._sync_contact_odoo1_and_odoo2()
        return res

    def _prepare_partner_vals(self):
        self.ensure_one()
        display_name = self.contact_name or self.partner_name or self.name
        return {
            'name': display_name,
            'email': self.email_from or False,
            'phone': self.phone or False,
            'x_customer_code': self.x_customer_code or False,
            'x_lead_source_note': self.x_lead_source_note or False,
        }

    def _get_or_create_odoo1_partner(self, partner_vals):
        self.ensure_one()
        Partner = self.env['res.partner']
        partner = self.partner_id

        if not partner:
            if self.email_from:
                partner = Partner.search([('email', '=ilike', self.email_from.strip())], limit=1)
            elif self.phone:
                partner = Partner.search([('phone', '=', self.phone.strip())], limit=1)

        if partner:
            partner.with_context(skip_contact_sync=True).write(partner_vals)
        else:
            partner = Partner.with_context(skip_contact_sync=True).create(partner_vals)

        if self.partner_id != partner:
            self.with_context(skip_contact_sync=True).write({'partner_id': partner.id})

        return partner

    def _sync_contact_odoo1_and_odoo2(self):
        self.ensure_one()
        partner_vals = self._prepare_partner_vals()
        if not partner_vals.get('name'):
            return

        # 1. Tạo / cập nhật Contact ở Odoo 1
        partner = self._get_or_create_odoo1_partner(partner_vals)

        # 2. Đồng bộ Contact sang Odoo 2 qua XML-RPC
        self._push_partner_to_odoo2(partner, partner_vals)

    def _get_odoo2_config(self):
        get_param = self.env['ir.config_parameter'].sudo().get_param
        return {
            'url': get_param('odoo2_sync.url'),
            'db': get_param('odoo2_sync.db'),
            'username': get_param('odoo2_sync.username'),
            'api_key': get_param('odoo2_sync.api_key'),
        }

    def _push_partner_to_odoo2(self, partner, partner_vals):
        cfg = self._get_odoo2_config()
        if not all([cfg['url'], cfg['db'], cfg['username'], cfg['api_key']]):
            _logger.warning('Chưa cấu hình đầy đủ thông tin kết nối Odoo 2 trong System Parameters.')
            return

        base_url = cfg['url'].rstrip('/')
        try:
            common = xmlrpc.client.ServerProxy(f"{base_url}/xmlrpc/2/common", allow_none=True)
            uid = common.authenticate(cfg['db'], cfg['username'], cfg['api_key'], {})
            if not uid:
                raise ValueError('Xác thực XML-RPC với Odoo 2 thất bại.')

            models_proxy = xmlrpc.client.ServerProxy(f"{base_url}/xmlrpc/2/object", allow_none=True)

            # Loại bỏ các key có giá trị False/None trước khi ghi sang Odoo 2
            payload = {k: v for k, v in partner_vals.items() if v not in (False, None, '')}
            if not payload.get('name'):
                payload['name'] = partner.name

            odoo2_id = partner.odoo2_partner_id
            if not odoo2_id and partner.email:
                found_ids = models_proxy.execute_kw(
                    cfg['db'],
                    uid,
                    cfg['api_key'],
                    'res.partner',
                    'search',
                    [[['email', '=ilike', partner.email.strip()]]],
                    {'limit': 1},
                )
                if found_ids:
                    odoo2_id = found_ids[0]

            if odoo2_id:
                models_proxy.execute_kw(
                    cfg['db'],
                    uid,
                    cfg['api_key'],
                    'res.partner',
                    'write',
                    [[odoo2_id], payload],
                )
            else:
                odoo2_id = models_proxy.execute_kw(
                    cfg['db'],
                    uid,
                    cfg['api_key'],
                    'res.partner',
                    'create',
                    [payload],
                )

            if odoo2_id and partner.odoo2_partner_id != odoo2_id:
                partner.with_context(skip_contact_sync=True).write({'odoo2_partner_id': odoo2_id})

        except Exception as exc:
            _logger.error('Lỗi đồng bộ Partner ID %s sang Odoo 2: %s', partner.id, exc)