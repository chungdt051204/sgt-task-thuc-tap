import json
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class GoogleSheetDealLog(models.Model):
    _name = "google.sheet.deal.log"
    _description = "Google Sheet Deal Sync Queue & Log"
    _order = "create_date desc, id desc"

    name = fields.Char(string="Reference", required=True, copy=False, default="New")
    lead_id = fields.Many2one("crm.lead", string="CRM Deal", ondelete="set null", index=True)
    deal_id_snapshot = fields.Integer(string="Deal ID")
    deal_name = fields.Char(string="Deal Name")
    payload_json = fields.Text(string="Row Payload (JSON)", required=True)
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("synced", "Synced"),
            ("failed", "Failed"),
        ],
        string="Status",
        default="pending",
        required=True,
        index=True,
    )
    retry_count = fields.Integer(string="Retry Count", default=0)
    max_retries = fields.Integer(string="Max Retries", default=5)
    last_error = fields.Text(string="Last Error")
    last_attempt_at = fields.Datetime(string="Last Attempt At")
    synced_at = fields.Datetime(string="Synced At")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == "New":
                seq = self.env["ir.sequence"].next_by_code("google.sheet.deal.log")
                vals["name"] = seq or "GS-LOG"
        return super().create(vals_list)

    @api.model
    def enqueue_failed_lead(self, lead, row_values, error_message=""):
        """
        Tạo bản ghi log/queue khi gửi Google Sheet lỗi.
        Bọc try/except để không làm ảnh hưởng transaction chính.
        """
        try:
            existing = self.search(
                [
                    ("deal_id_snapshot", "=", lead.id),
                    ("state", "in", ["pending", "failed"]),
                ],
                limit=1,
            )
            payload_str = json.dumps(row_values, ensure_ascii=False)
            now = fields.Datetime.now()
            if existing:
                existing.write(
                    {
                        "lead_id": lead.id,
                        "deal_name": lead.name,
                        "payload_json": payload_str,
                        "state": "failed",
                        "last_error": error_message,
                        "last_attempt_at": now,
                    }
                )
                return existing

            return self.create(
                {
                    "lead_id": lead.id,
                    "deal_id_snapshot": lead.id,
                    "deal_name": lead.name,
                    "payload_json": payload_str,
                    "state": "failed",
                    "retry_count": 0,
                    "last_error": error_message,
                    "last_attempt_at": now,
                }
            )
        except Exception:
            _logger.exception("Failed to enqueue Google Sheet log for lead %s", lead.id)
            return self.browse()

    def _get_row_values(self):
        self.ensure_one()
        try:
            data = json.loads(self.payload_json or "[]")
            if isinstance(data, list):
                return data
        except Exception:
            pass
        if self.lead_id:
            return self.lead_id._prepare_sheet_row_values(sync_status="Synced")
        return [self.deal_id_snapshot or "", self.deal_name or "", "", "", "", 0.0, "", "", "", "", "Synced"]

    def action_retry_sync(self):
        """Thử đẩy lại các dòng đang pending hoặc failed."""
        target_model = self.env["crm.lead"].sudo()
        for rec in self:
            if rec.state == "synced":
                continue
            now = fields.Datetime.now()
            next_retry = (rec.retry_count or 0) + 1
            try:
                row_values = list(rec._get_row_values())
                if len(row_values) >= 11:
                    row_values[-1] = "Synced"
                target_model._push_row_to_google_sheet(row_values)
                rec.write(
                    {
                        "state": "synced",
                        "retry_count": next_retry,
                        "last_error": False,
                        "last_attempt_at": now,
                        "synced_at": now,
                    }
                )
            except Exception as exc:
                err_msg = str(exc).strip() or exc.__class__.__name__
                _logger.warning(
                    "Retry #%s failed for google.sheet.deal.log %s: %s",
                    next_retry,
                    rec.name,
                    err_msg,
                )
                rec.write(
                    {
                        "state": "failed",
                        "retry_count": next_retry,
                        "last_error": err_msg,
                        "last_attempt_at": now,
                    }
                )

    @api.model
    def _cron_retry_failed_syncs(self, batch_limit=50):
        """Hàm được ir.cron gọi định kỳ để xử lý hàng đợi lỗi."""
        records = self.search(
            [("state", "in", ["pending", "failed"])],
            limit=batch_limit,
            order="id asc",
        )
        eligible = records.filtered(lambda r: (r.retry_count or 0) < (r.max_retries or 5))
        if eligible:
            eligible.action_retry_sync()