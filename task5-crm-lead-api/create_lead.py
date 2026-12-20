import csv
import xmlrpc.client
from config import ODOO_URL, ODOO_DB, ODOO_USERNAME, ODOO_PASSWORD


def get_odoo_client():
    common = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/common")
    uid = common.authenticate(ODOO_DB, ODOO_USERNAME, ODOO_PASSWORD, {})
    if not uid:
        raise RuntimeError("Xac thuc Odoo that bai. Kiem tra lai DB, username, password.")
    models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")
    return uid, models


def find_existing_lead(models, uid, deal_id):
    lead_ids = models.execute_kw(
        ODOO_DB,
        uid,
        ODOO_PASSWORD,
        "crm.lead",
        "search",
        [[["x_deal_id", "=", deal_id]]],
    )
    return lead_ids[0] if lead_ids else None


def sync_leads_from_csv(csv_path):
    uid, models = get_odoo_client()

    with open(csv_path, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            deal_id = row["deal_id"].strip()
            vals = {
                "name": row["name"].strip(),
                "contact_name": row["contact_name"].strip(),
                "phone": row["phone"].strip(),
                "email_from": row["email"].strip(),
                "x_event": row["event"].strip(),
                "x_event_location": row["event_location"].strip(),
                "x_deal_id": deal_id,
            }

            existing_id = find_existing_lead(models, uid, deal_id)
            if existing_id:
                models.execute_kw(
                    ODOO_DB,
                    uid,
                    ODOO_PASSWORD,
                    "crm.lead",
                    "write",
                    [[existing_id], vals],
                )
                print(f"[UPDATED] {deal_id} -> Lead ID {existing_id}")
            else:
                new_id = models.execute_kw(
                    ODOO_DB,
                    uid,
                    ODOO_PASSWORD,
                    "crm.lead",
                    "create",
                    [vals],
                )
                print(f"[CREATED] {deal_id} -> Lead ID {new_id}")


if __name__ == "__main__":
    sync_leads_from_csv("sample_deals.csv")