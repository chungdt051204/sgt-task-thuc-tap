import base64
import hashlib
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

SHEET_HEADERS = [
    "Deal ID",
    "Deal Name",
    "Contact",
    "Phone",
    "Email",
    "Amount",
    "Salesperson",
    "Event",
    "Event Location",
    "Created Date",
    "Sync Odoo2 Status",
]

SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CREDENTIALS_PATH = "/mnt/task11-addons/log_deal_odoo_to_google_sheet/credentials.json"
_TOKEN_CACHE = {}


def _b64url_encode(data_bytes):
    return base64.urlsafe_b64encode(data_bytes).rstrip(b"=").decode("ascii")


def _sign_jwt_rs256(private_key_pem, payload_dict):
    header = {"alg": "RS256", "typ": "JWT"}
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(payload_dict, separators=(',', ':')).encode('utf-8'))}"
    ).encode("ascii")

    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        key = serialization.load_pem_private_key(private_key_pem.encode("utf-8"), password=None)
        signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        return f"{signing_input.decode('ascii')}.{_b64url_encode(signature)}"
    except ImportError as exc:
        raise RuntimeError(
            "Missing 'cryptography' library in Odoo container to sign Service Account JWT"
        ) from exc


class CrmLead(models.Model):
    _inherit = "crm.lead"

    def _get_credentials_file_path(self):
        if os.path.exists(CREDENTIALS_PATH):
            return CREDENTIALS_PATH
        module_credentials = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "credentials.json")
        )
        return module_credentials

    def _get_google_sheet_config(self):
        icp = self.env["ir.config_parameter"].sudo()
        spreadsheet_id = (
            icp.get_param("google_sheet_id")
            or icp.get_param("google_sheet.spreadsheet_id")
            or ""
        ).strip()
        sheet_name = (icp.get_param("google_sheet.sheet_name") or "Sheet1").strip() or "Sheet1"
        return {
            "spreadsheet_id": spreadsheet_id,
            "credentials_path": self._get_credentials_file_path(),
            "sheet_name": sheet_name,
        }

    def _get_service_account_token(self, credentials_path):
        if not credentials_path or not os.path.exists(credentials_path):
            raise FileNotFoundError(f"Service Account JSON not found at: {credentials_path}")

        with open(credentials_path, "r", encoding="utf-8") as f:
            sa_info = json.load(f)

        client_email = sa_info.get("client_email")
        private_key = sa_info.get("private_key")
        token_uri = sa_info.get("token_uri") or TOKEN_URL
        if not client_email or not private_key:
            raise ValueError("Invalid Service Account JSON: missing client_email or private_key")

        cache_key = hashlib.sha256(f"{client_email}:{credentials_path}".encode("utf-8")).hexdigest()
        now = int(time.time())
        cached = _TOKEN_CACHE.get(cache_key)
        if cached and cached.get("expires_at", 0) - 60 > now:
            return cached["access_token"]

        assertion = _sign_jwt_rs256(
            private_key,
            {
                "iss": client_email,
                "scope": SHEETS_SCOPE,
                "aud": token_uri,
                "iat": now,
                "exp": now + 3600,
            },
        )
        form_data = urllib.parse.urlencode(
            {
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            token_uri,
            data=form_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                token_data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OAuth2 token error {exc.code}: {err_body}") from exc

        access_token = token_data.get("access_token")
        if not access_token:
            raise RuntimeError(f"OAuth2 token response missing access_token: {token_data}")

        expires_in = int(token_data.get("expires_in") or 3600)
        _TOKEN_CACHE[cache_key] = {
            "access_token": access_token,
            "expires_at": now + expires_in,
        }
        return access_token

    def _prepare_sheet_row_values(self, event_name="", event_location="", sync_status="Synced"):
        self.ensure_one()
        contact_name = self.partner_id.name or self.contact_name or ""
        salesperson_name = self.user_id.name or ""
        created_str = (
            fields.Datetime.to_string(fields.Datetime.context_timestamp(self, self.create_date))
            if self.create_date
            else ""
        )
        return [
            self.id or "",
            self.name or "",
            contact_name,
            self.phone or "",
            self.email_from or "",
            float(self.expected_revenue or 0.0),
            salesperson_name,
            event_name or self.env.context.get("sheet_event_name") or "",
            event_location or self.env.context.get("sheet_event_location") or "",
            created_str,
            sync_status,
        ]

    def _push_row_to_google_sheet(self, row_values):
        cfg = self._get_google_sheet_config()
        if not cfg["spreadsheet_id"]:
            raise ValueError("Missing google_sheet_id in System Parameters")

        access_token = self._get_service_account_token(cfg["credentials_path"])
        range_param = urllib.parse.quote(f"{cfg['sheet_name']}!A:K")
        url = (
            f"https://sheets.googleapis.com/v4/spreadsheets/{cfg['spreadsheet_id']}"
            f"/values/{range_param}:append?valueInputOption=USER_ENTERED"
        )
        body = json.dumps({"values": [row_values]}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Authorization": f"Bearer {access_token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status >= 400:
                    raise RuntimeError(f"Google Sheets API returned HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Google Sheets HTTPError {exc.code}: {err_body}") from exc

    def action_sync_to_google_sheet(self, event_name="", event_location="", create_queue_on_fail=True):
        for lead in self:
            row_values = lead._prepare_sheet_row_values(
                event_name=event_name,
                event_location=event_location,
                sync_status="Synced",
            )
            try:
                lead._push_row_to_google_sheet(row_values)
            except Exception as exc:
                err_msg = str(exc).strip() or exc.__class__.__name__
                _logger.error(
                    "Failed syncing crm.lead (id=%s, name=%s) to Google Sheet: %s",
                    lead.id,
                    lead.name,
                    err_msg,
                )
                if create_queue_on_fail and "google.sheet.deal.log" in self.env:
                    try:
                        failed_row = list(row_values)
                        failed_row[-1] = "Failed"
                        self.env["google.sheet.deal.log"].sudo().enqueue_failed_lead(
                            lead=lead,
                            row_values=failed_row,
                            error_message=err_msg,
                        )
                    except Exception:
                        _logger.exception(
                            "Failed creating google.sheet.deal.log entry for crm.lead %s",
                            lead.id,
                        )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if not self.env.context.get("skip_google_sheet_sync"):
            records.action_sync_to_google_sheet()
        return records