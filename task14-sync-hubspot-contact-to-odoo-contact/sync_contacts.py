import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import load_config
from hubspot_client import HubSpotClient
from normalizer import build_full_name, norm_email, norm_phone, norm_website
from odoo_client import OdooPartnerClient


def load_last_sync(path_str: str) -> datetime | None:
    p = Path(path_str)
    if not p.exists():
        return None
    raw = json.loads(p.read_text(encoding="utf-8")).get("last_sync_utc")
    if not raw:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)


def save_last_sync(path_str: str, dt: datetime) -> None:
    Path(path_str).write_text(
        json.dumps({"last_sync_utc": dt.astimezone(timezone.utc).isoformat()}, indent=2),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync HubSpot Contacts to Odoo res.partner")
    parser.add_argument("--full", action="store_true", help="Sync all contacts ignoring state.json")
    args = parser.parse_args()

    cfg = load_config()
    run_start = datetime.now(timezone.utc)
    last_sync = None if args.full else load_last_sync(cfg.state_file)

    since_ms = None
    if last_sync:
        buffered = last_sync - timedelta(minutes=cfg.buffer_minutes)
        since_ms = int(buffered.timestamp() * 1000)

    hs = HubSpotClient(cfg.hubspot_token, cfg.hubspot_base_url)
    odoo = OdooPartnerClient(cfg.odoo_url, cfg.odoo_db, cfg.odoo_user, cfg.odoo_api_key)

    contacts = hs.fetch_contacts(since_ms=since_ms, limit=cfg.page_size)
    created = updated = 0

    for c in contacts:
        props = c.get("properties", {})
        hs_id = str(c.get("id") or props.get("hs_object_id") or "").strip()
        email = norm_email(props.get("email"))
        phone = norm_phone(props.get("phone"))
        mobile = norm_phone(props.get("mobilephone"))
        primary_phone = phone or mobile
        country_id = odoo.find_country_id(props.get("country"))

        vals = {
            "name": build_full_name(props.get("firstname"), props.get("lastname"), email),
            "email": email or False,
            "phone": primary_phone or False,
            "function": (props.get("jobtitle") or "").strip() or False,
            "website": norm_website(props.get("website")) or False,
            "x_hubspot_contact_id": hs_id or False,
        }
        if country_id:
            vals["country_id"] = country_id

        action, partner_id = odoo.upsert_partner(hs_id, email, primary_phone, vals)
        if action == "created":
            created += 1
        else:
            updated += 1
        print(f"[{action.upper()}] hs_id={hs_id} -> res.partner id={partner_id}")

    save_last_sync(cfg.state_file, run_start)
    print(f"Done. Total={len(contacts)}, created={created}, updated={updated}")


if __name__ == "__main__":
    main()