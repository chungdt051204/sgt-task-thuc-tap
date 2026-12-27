from datetime import datetime, timedelta, timezone
import xmlrpc.client


class OdooClient:
    def __init__(self, url: str, db: str, user: str, api_key: str):
        self.url = url
        self.db = db
        self.user = user
        self.api_key = api_key
        self.common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
        self.models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object")
        self.uid = self.common.authenticate(self.db, self.user, self.api_key, {})
        if not self.uid:
            raise RuntimeError("Odoo authentication failed. Check ODOO_URL/DB/USER/API_KEY.")

    def fetch_leads(self, last_sync_iso: str | None = None, buffer_minutes: int = 5) -> list[dict]:
        domain = []
        if last_sync_iso:
            dt = datetime.fromisoformat(last_sync_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
            dt_buffered = dt - timedelta(minutes=buffer_minutes)
            odoo_dt = dt_buffered.strftime("%Y-%m-%d %H:%M:%S")
            domain = [["write_date", ">=", odoo_dt]]

        fields = ["id", "name", "phone", "email_from", "expected_revenue", "stage_id", "write_date"]
        rows = self.models.execute_kw(
            self.db,
            self.uid,
            self.api_key,
            "crm.lead",
            "search_read",
            [domain],
            {"fields": fields},
        )

        result = []
        for r in rows:
            stage_val = r.get("stage_id")
            stage_name = stage_val[1] if isinstance(stage_val, (list, tuple)) and len(stage_val) > 1 else ""
            result.append({
                "deal_id": str(r["id"]),
                "phone": r.get("phone") or "",
                "email": r.get("email_from") or "",
                "amount": r.get("expected_revenue") if r.get("expected_revenue") is not None else 0,
                "stage": stage_name,
                "modified_date": r.get("write_date") or "",
            })
        return result