import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from config import load_config
from normalizer import norm_amount, norm_email, norm_id, norm_phone, norm_stage
from odoo_client import OdooClient
from sheets_client import SheetsClient

COMPARE_FIELDS = ["phone", "email", "amount", "stage"]

# Map tên stage giữa Odoo và Sheet nếu 2 bên đặt tên khác nhau (lowercase)
STAGE_MAP = {
    # "new": "lead",
    # "won": "closed won",
}


def load_state(state_file: str) -> str | None:
    p = Path(state_file)
    if not p.exists():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    return data.get("last_sync_utc")


def save_state(state_file: str, iso_ts: str) -> None:
    p = Path(state_file)
    p.write_text(json.dumps({"last_sync_utc": iso_ts}, indent=2), encoding="utf-8")


def normalize_record(rec: dict) -> dict:
    return {
        "deal_id": norm_id(rec.get("deal_id")),
        "phone": norm_phone(rec.get("phone")),
        "email": norm_email(rec.get("email")),
        "amount": norm_amount(rec.get("amount")),
        "stage": norm_stage(rec.get("stage"), STAGE_MAP),
        "modified_date": str(rec.get("modified_date") or "").strip(),
    }


def reconcile_records(odoo_rows: list[dict], sheet_rows: list[dict], incremental: bool, last_sync_iso: str | None) -> list[list]:
    odoo_map = {norm_id(r["deal_id"]): r for r in odoo_rows if norm_id(r.get("deal_id"))}
    sheet_map = {norm_id(r["deal_id"]): r for r in sheet_rows if norm_id(r.get("deal_id"))}

    # Nếu chạy incremental và Sheet có cột modified_date, chỉ lọc các deal thuộc batch Odoo vừa đổi
    # hoặc có modified_date >= last_sync_iso trên Sheet
    if incremental and last_sync_iso:
        candidate_ids = set(odoo_map.keys())
        for deal_id, s_row in sheet_map.items():
            s_mod = str(s_row.get("modified_date") or "").strip()
            if s_mod and s_mod >= last_sync_iso[:19].replace("T", " "):
                candidate_ids.add(deal_id)
    else:
        candidate_ids = set(odoo_map.keys()) | set(sheet_map.keys())

    diffs: list[list] = []
    for deal_id in sorted(candidate_ids):
        o_raw = odoo_map.get(deal_id)
        s_raw = sheet_map.get(deal_id)

        if o_raw and not s_raw:
            diffs.append([deal_id, "ALL", str(o_raw.get("deal_id", deal_id)), "", "ONLY_IN_ODOO"])
            continue
        if s_raw and not o_raw:
            diffs.append([deal_id, "ALL", "", str(s_raw.get("deal_id", deal_id)), "ONLY_IN_SHEET"])
            continue

        o_norm = normalize_record(o_raw)
        s_norm = normalize_record(s_raw)
        for field in COMPARE_FIELDS:
            if o_norm[field] != s_norm[field]:
                diffs.append([
                    deal_id,
                    field,
                    str(o_raw.get(field, "")),
                    str(s_raw.get(field, "")),
                    "MISMATCH",
                ])
    return diffs


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile Odoo crm.lead and Google Sheets deals")
    parser.add_argument("--full", action="store_true", help="Ignore last_sync_utc and compare all records")
    args = parser.parse_args()

    cfg = load_config()
    run_start_iso = datetime.now(timezone.utc).isoformat()
    last_sync_iso = None if args.full else load_state(cfg.sync_state_file)

    odoo = OdooClient(cfg.odoo_url, cfg.odoo_db, cfg.odoo_user, cfg.odoo_api_key)
    sheets = SheetsClient(cfg.google_credentials_file)

    odoo_rows = odoo.fetch_leads(
        last_sync_iso=last_sync_iso,
        buffer_minutes=cfg.sync_buffer_minutes,
    )
    sheet_rows = sheets.read_deals(cfg.source_spreadsheet_id, cfg.source_sheet_range)

    diffs = reconcile_records(
        odoo_rows=odoo_rows,
        sheet_rows=sheet_rows,
        incremental=not args.full,
        last_sync_iso=last_sync_iso,
    )

    sheets.write_results(
        spreadsheet_id=cfg.result_spreadsheet_id,
        sheet_name=cfg.result_sheet_name,
        rows=diffs,
        mode=cfg.write_mode,
    )
    save_state(cfg.sync_state_file, run_start_iso)
    print(f"Done. Found {len(diffs)} discrepancy row(s). State updated to {run_start_iso}")


if __name__ == "__main__":
    main()