"""Đơn hàng / cơ hội thay đổi thì tính lại KPI của nhân viên liên quan."""
from odoo import api, models


def refresh(env, user_ids):
    if user_ids:
        env["sales.kpi"].sudo().search(
            [("user_id", "in", list(user_ids))])._update_actuals()


class SaleOrder(models.Model):
    _inherit = "sale.order"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        refresh(self.env, set(records.sudo().user_id.ids))
        return records

    def write(self, vals):
        if not {"state", "user_id", "date_order", "order_line"} & set(vals):
            return super().write(vals)
        users = set(self.sudo().user_id.ids)
        result = super().write(vals)
        refresh(self.env, users | set(self.sudo().user_id.ids))
        return result

    def unlink(self):
        users = set(self.sudo().user_id.ids)
        result = super().unlink()
        refresh(self.env, users)
        return result


class CrmLead(models.Model):
    _inherit = "crm.lead"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        refresh(self.env, set(records.sudo().user_id.ids))
        return records

    def write(self, vals):
        if not {"user_id", "type", "active", "stage_id", "probability", "date_closed"} & set(vals):
            return super().write(vals)
        users = set(self.sudo().user_id.ids)
        result = super().write(vals)
        refresh(self.env, users | set(self.sudo().user_id.ids))
        return result

    def unlink(self):
        users = set(self.sudo().user_id.ids)
        result = super().unlink()
        refresh(self.env, users)
        return result
