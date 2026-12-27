import calendar
import random
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError

DEFAULT_TZ = "Asia/Ho_Chi_Minh"
INPUT_FIELDS = {"user_id", "month", "target_revenue", "target_deals"}


class SalesKpi(models.Model):
    _name = "sales.kpi"
    _description = "Sales KPI theo tháng"
    _order = "month desc, rank, id"

    user_id = fields.Many2one("res.users", "Nhân viên", required=True,
                              index=True, domain=[("share", "=", False)])
    team_id = fields.Many2one(related="user_id.sale_team_id", store=True,
                              string="Phòng kinh doanh")
    month = fields.Date("Tháng", required=True,
                        default=lambda s: fields.Date.context_today(s).replace(day=1))
    currency_id = fields.Many2one("res.currency",
                                  default=lambda s: s.env.company.currency_id)
    target_revenue = fields.Monetary("Mục tiêu doanh số")
    target_deals = fields.Integer("Mục tiêu deal")
    actual_revenue = fields.Monetary("Doanh số thực tế", readonly=True)
    won_deals = fields.Integer("Deal thắng", readonly=True)
    lost_deals = fields.Integer("Deal thua", readonly=True)
    conversion_rate = fields.Float("Tỉ lệ chuyển đổi", readonly=True, aggregator="avg")
    revenue_rate = fields.Float("% đạt doanh số", readonly=True, aggregator="avg")
    forecast_revenue = fields.Monetary("Dự báo cuối tháng", readonly=True)
    status = fields.Selection([
        ("achieved", "Đạt"),
        ("on_track", "Đúng tiến độ"),
        ("at_risk", "Nguy cơ không đạt"),
        ("missed", "Không đạt"),
    ], "Trạng thái", readonly=True)
    rank = fields.Integer("Xếp hạng", readonly=True, aggregator=None)

    _user_month_uniq = models.Constraint(
        "unique(user_id, month)", "Mỗi nhân viên chỉ có 1 KPI mỗi tháng.")

    @api.depends("user_id", "month")
    def _compute_display_name(self):
        for kpi in self:
            month = kpi.month.strftime("%m/%Y") if kpi.month else ""
            kpi.display_name = f"{kpi.user_id.name or ''} - {month}"

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("month"):
                vals["month"] = fields.Date.to_date(vals["month"]).replace(day=1)
        records = super().create(vals_list)
        records.sudo()._update_actuals()
        return records

    def write(self, vals):
        if vals.get("month"):
            vals["month"] = fields.Date.to_date(vals["month"]).replace(day=1)
        old_months = set(self.mapped("month"))
        result = super().write(vals)
        if INPUT_FIELDS & set(vals):
            self.sudo()._update_actuals()
            self.sudo()._update_ranks(old_months)
        return result

    def action_refresh(self):
        self.check_access("read")
        self.sudo()._update_actuals()

    @api.model
    def _cron_refresh(self):
        self.search([])._update_actuals()

    def _month_bounds(self):
        """Đầu/cuối tháng theo múi giờ nhân viên, đổi sang UTC."""
        tz = ZoneInfo(self.user_id.tz or DEFAULT_TZ)

        def to_utc(day):
            local = datetime.combine(day, time.min, tzinfo=tz)
            return local.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)

        return to_utc(self.month), to_utc(self.month + relativedelta(months=1))

    def _update_actuals(self):
        today = fields.Date.context_today(self.with_context(tz=DEFAULT_TZ))
        for kpi in self:
            start, end = kpi._month_bounds()
            orders = self.env["sale.order"].sudo().search([
                ("user_id", "=", kpi.user_id.id), ("state", "=", "sale"),
                ("date_order", ">=", start), ("date_order", "<", end),
            ])
            revenue = sum(o.amount_untaxed / (o.currency_rate or 1.0) for o in orders)

            Lead = self.env["crm.lead"].sudo().with_context(active_test=False)
            domain = [
                ("user_id", "=", kpi.user_id.id), ("type", "=", "opportunity"),
                ("date_closed", ">=", start), ("date_closed", "<", end),
            ]
            won = Lead.search_count(domain + [("won_status", "=", "won")])
            lost = Lead.search_count(domain + [("won_status", "=", "lost")])

            days = calendar.monthrange(kpi.month.year, kpi.month.month)[1]
            elapsed = min(max((today - kpi.month).days + 1, 0), days)
            ratio = days / elapsed if elapsed else 0
            forecast, forecast_deals = revenue * ratio, won * ratio

            if (kpi.target_revenue or kpi.target_deals) and \
                    revenue >= kpi.target_revenue and won >= kpi.target_deals:
                status = "achieved"
            elif elapsed == days and today > kpi.month + timedelta(days=days - 1):
                status = "missed"
            elif not elapsed or (forecast >= kpi.target_revenue
                                 and forecast_deals >= kpi.target_deals):
                status = "on_track"
            else:
                status = "at_risk"

            kpi.write({
                "actual_revenue": revenue,
                "won_deals": won,
                "lost_deals": lost,
                "conversion_rate": won / (won + lost) if won + lost else 0,
                "revenue_rate": revenue / kpi.target_revenue if kpi.target_revenue else 0,
                "forecast_revenue": forecast,
                "status": status,
            })
        self._update_ranks()

    def _update_ranks(self, extra_months=()):
        for month in set(self.mapped("month")) | set(extra_months):
            kpis = self.sudo().search([("month", "=", month)])
            ordered = kpis.sorted(
                lambda k: (k.revenue_rate, k.actual_revenue), reverse=True)
            for position, kpi in enumerate(ordered, 1):
                kpi.rank = position

    @api.model
    def action_generate_kpi(self):
        """Tạo KPI còn thiếu (7 tháng gần nhất) từ đơn hàng và cơ hội đang có."""
        self.check_access("create")
        this_month = fields.Date.context_today(self).replace(day=1)
        users = self.env["res.users"].search([("share", "=", False)])
        for user in users:
            for back in range(7):
                month = this_month - relativedelta(months=back)
                if self.search_count([("user_id", "=", user.id), ("month", "=", month)]):
                    continue  # giữ nguyên target đã nhập
                kpi = self.create({"user_id": user.id, "month": month})
                # target mẫu quanh số thực tế để có cả đạt lẫn không đạt
                revenue = kpi.actual_revenue * random.uniform(0.8, 1.3)
                kpi.write({
                    "target_revenue": round(revenue, -3) or 10000,
                    "target_deals": max(kpi.won_deals + random.randint(-1, 2), 1),
                })
        self.search([])._update_actuals()
        return self.env["ir.actions.actions"]._for_xml_id(f"{self._module}.action_sales_kpi")
