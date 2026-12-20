import os
import time
import logging
from datetime import datetime, timezone
import requests
import gspread
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

# Cấu hình Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("sync_deals.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

load_dotenv()

HUBSPOT_TOKEN = os.getenv("HUBSPOT_ACCESS_TOKEN")
SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
CREDS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")
DEALS_TAB = os.getenv("DEALS_WORKSHEET_NAME", "Deals")
METADATA_TAB = os.getenv("METADATA_WORKSHEET_NAME", "Metadata")

DEAL_PROPERTIES = [
    "dealname",
    "amount",
    "pipeline",
    "dealstage",
    "hubspot_owner_id",
    "createdate",
    "closedate",
    "hs_lastmodifieddate"
]

SHEET_HEADERS = [
    "Deal ID",
    "Deal Name",
    "Amount",
    "Pipeline",
    "Deal Stage",
    "Owner",
    "Create Date",
    "Close Date",
    "Last Modified",
    "Associated Contact"
]


def hubspot_headers():
    return {
        "Authorization": f"Bearer {HUBSPOT_TOKEN}",
        "Content-Type": "application/json"
    }


def connect_google_sheets():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = Credentials.from_service_account_file(CREDS_PATH, scopes=scopes)
    client = gspread.authorize(creds)
    return client.open_by_key(SHEET_ID)


def get_or_create_worksheet(spreadsheet, title, headers=None):
    try:
        ws = spreadsheet.worksheet(title)
    except gspread.WorksheetNotFound:
        logging.info(f"Không tìm thấy tab '{title}', đang tạo mới...")
        ws = spreadsheet.add_worksheet(title=title, rows=1000, cols=15)
        if headers:
            ws.append_row(headers)
    return ws


def get_last_sync_timestamp(metadata_ws):
    records = metadata_ws.get_all_values()
    if len(records) < 2:
        metadata_ws.clear()
        metadata_ws.append_row(["key", "last_sync_iso", "last_sync_epoch_ms"])
        return None

    for row in records[1:]:
        if row and row[0] == "deals_sync" and len(row) >= 3 and row[2].isdigit():
            logging.info(f"Tìm thấy mốc last_sync trước đó: {row[1]} ({row[2]} ms)")
            return int(row[2])
    return None


def update_last_sync_timestamp(metadata_ws, sync_start_dt):
    iso_str = sync_start_dt.isoformat()
    epoch_ms = str(int(sync_start_dt.timestamp() * 1000))

    records = metadata_ws.get_all_values()
    row_index = None
    for idx, row in enumerate(records, start=1):
        if row and row[0] == "deals_sync":
            row_index = idx
            break

    new_row = ["deals_sync", iso_str, epoch_ms]
    if row_index:
        metadata_ws.update(range_name=f"A{row_index}:C{row_index}", values=[new_row])
    else:
        metadata_ws.append_row(new_row)
    logging.info(f"Đã cập nhật last_sync mới: {iso_str}")


def fetch_owners_map():
    """Lấy danh sách Owners từ HubSpot để map owner_id -> Tên (Email)."""
    url = "https://api.hubapi.com/crm/v3/owners/"
    owners_map = {}
    after = None

    try:
        while True:
            params = {"limit": 100}
            if after:
                params["after"] = after
            res = requests.get(url, headers=hubspot_headers(), params=params, timeout=20)
            if not res.ok:
                logging.warning(f"Không lấy được danh sách Owners (HTTP {res.status_code}), sẽ hiển thị Owner ID.")
                return owners_map
            data = res.json()
            for owner in data.get("results", []):
                oid = str(owner.get("id", ""))
                full_name = f"{owner.get('firstName', '')} {owner.get('lastName', '')}".strip()
                email = owner.get("email", "")
                label = f"{full_name} ({email})" if full_name and email else (full_name or email or oid)
                owners_map[oid] = label

            after = data.get("paging", {}).get("next", {}).get("after")
            if not after:
                break
    except Exception as e:
        logging.warning(f"Lỗi khi tải Owners map: {e}")

    return owners_map


def fetch_pipelines_map():
    """Lấy tên hiển thị của Pipeline và Deal Stage."""
    url = "https://api.hubapi.com/crm/v3/pipelines/deals"
    pipeline_map = {}
    stage_map = {}

    try:
        res = requests.get(url, headers=hubspot_headers(), timeout=20)
        if not res.ok:
            return pipeline_map, stage_map
        for p in res.json().get("results", []):
            pid = str(p.get("id", ""))
            pipeline_map[pid] = p.get("label", pid)
            for s in p.get("stages", []):
                sid = str(s.get("id", ""))
                stage_map[sid] = s.get("label", sid)
    except Exception as e:
        logging.warning(f"Không tải được Pipelines map: {e}")

    return pipeline_map, stage_map


def fetch_hubspot_deals(last_sync_ms=None):
    """Lấy danh sách Deals có Pagination và lọc theo hs_lastmodifieddate nếu có last_sync."""
    url = "https://api.hubapi.com/crm/v3/objects/deals/search"
    all_deals = []
    after = None

    while True:
        payload = {
            "properties": DEAL_PROPERTIES,
            "limit": 100,
            "sorts": [{"propertyName": "hs_lastmodifieddate", "direction": "ASCENDING"}]
        }

        if last_sync_ms:
            payload["filterGroups"] = [
                {
                    "filters": [
                        {
                            "propertyName": "hs_lastmodifieddate",
                            "operator": "GTE",
                            "value": str(last_sync_ms)
                        }
                    ]
                }
            ]

        if after:
            payload["after"] = after

        res = requests.post(url, headers=hubspot_headers(), json=payload, timeout=30)
        if res.status_code == 429:
            logging.warning("Chạm giới hạn rate limit HubSpot API, nghỉ 5 giây...")
            time.sleep(5)
            continue

        res.raise_for_status()
        data = res.json()
        results = data.get("results", [])
        all_deals.extend(results)
        logging.info(f"Đã tải trang Deals: +{len(results)} deals (Tổng tạm tính: {len(all_deals)})")

        after = data.get("paging", {}).get("next", {}).get("after")
        if not after:
            break

    return all_deals


def fetch_deal_associated_contacts(deal_ids):
    """
    Lấy danh sách Contact liên kết với từng Deal qua Batch Associations API,
    sau đó lấy thông tin Email / Tên của các Contact đó.
    Trả về dict: {deal_id: "Contact Name <email>, ..."}
    """
    if not deal_ids:
        return {}

    deal_to_contact_ids = {did: [] for did in deal_ids}
    all_contact_ids = set()

    # Bước 1: Batch read associations từ deals -> contacts (mỗi batch tối đa 100)
    assoc_url = "https://api.hubapi.com/crm/v4/associations/deals/contacts/batch/read"
    for i in range(0, len(deal_ids), 100):
        chunk = deal_ids[i:i + 100]
        payload = {"inputs": [{"id": did} for did in chunk]}
        res = requests.post(assoc_url, headers=hubspot_headers(), json=payload, timeout=25)
        if not res.ok:
            logging.warning(f"Lỗi lấy associations deals->contacts (HTTP {res.status_code})")
            continue

        for item in res.json().get("results", []):
            from_id = str(item.get("from", {}).get("id", ""))
            to_list = item.get("to", [])
            cids = [str(t.get("toObjectId")) for t in to_list if t.get("toObjectId")]
            if from_id in deal_to_contact_ids:
                deal_to_contact_ids[from_id].extend(cids)
                all_contact_ids.update(cids)

    if not all_contact_ids:
        return {did: "" for did in deal_ids}

    # Bước 2: Batch read chi tiết Contact (firstname, lastname, email, phone)
    contact_info_map = {}
    contact_batch_url = "https://api.hubapi.com/crm/v3/objects/contacts/batch/read"
    contact_id_list = list(all_contact_ids)

    for i in range(0, len(contact_id_list), 100):
        chunk = contact_id_list[i:i + 100]
        payload = {
            "properties": ["firstname", "lastname", "email", "phone"],
            "inputs": [{"id": cid} for cid in chunk]
        }
        res = requests.post(contact_batch_url, headers=hubspot_headers(), json=payload, timeout=25)
        if not res.ok:
            logging.warning(f"Lỗi batch read contacts (HTTP {res.status_code})")
            continue

        for c in res.json().get("results", []):
            cid = str(c.get("id", ""))
            p = c.get("properties") or {}
            name = f"{p.get('firstname') or ''} {p.get('lastname') or ''}".strip()
            email = (p.get("email") or "").strip()
            phone = (p.get("phone") or "").strip()

            if name and email:
                display = f"{name} ({email})"
            elif email:
                display = email
            elif name and phone:
                display = f"{name} ({phone})"
            else:
                display = name or phone or f"Contact #{cid}"

            contact_info_map[cid] = display

    # Bước 3: Ghép chuỗi hiển thị cho từng Deal
    result = {}
    for did, cids in deal_to_contact_ids.items():
        labels = [contact_info_map.get(cid, f"ID:{cid}") for cid in cids]
        result[did] = "; ".join(labels)

    return result


def format_deal_row(deal, owners_map, pipeline_map, stage_map, deal_contacts_map):
    deal_id = str(deal.get("id", "")).strip()
    props = deal.get("properties") or {}

    def clean(val):
        return str(val).strip() if val is not None else ""

    raw_amount = clean(props.get("amount"))
    try:
        amount_val = float(raw_amount) if raw_amount != "" else 0
    except ValueError:
        amount_val = raw_amount

    pipeline_id = clean(props.get("pipeline"))
    stage_id = clean(props.get("dealstage"))
    owner_id = clean(props.get("hubspot_owner_id"))

    pipeline_label = pipeline_map.get(pipeline_id, pipeline_id)
    stage_label = stage_map.get(stage_id, stage_id)
    owner_label = owners_map.get(owner_id, owner_id) if owner_id else "Unassigned"
    assoc_contact = deal_contacts_map.get(deal_id, "")

    return [
        deal_id,
        clean(props.get("dealname")),
        amount_val,
        pipeline_label,
        stage_label,
        owner_label,
        clean(props.get("createdate")),
        clean(props.get("closedate")),
        clean(props.get("hs_lastmodifieddate")),
        assoc_contact
    ]


def sync_deals():
    stats = {"read": 0, "created": 0, "updated": 0, "errors": 0}
    sync_start_dt = datetime.now(timezone.utc)

    logging.info("=== BẮT ĐẦU ĐỒNG BỘ HUBSPOT DEALS -> GOOGLE SHEET ===")

    try:
        spreadsheet = connect_google_sheets()
        deals_ws = get_or_create_worksheet(spreadsheet, DEALS_TAB, SHEET_HEADERS)
        metadata_ws = get_or_create_worksheet(spreadsheet, METADATA_TAB)

        existing_rows = deals_ws.get_all_values()
        if not existing_rows:
            deals_ws.append_row(SHEET_HEADERS)
            existing_rows = [SHEET_HEADERS]

        # Ánh xạ {deal_id: row_index} để chống duplicate
        id_to_row_map = {}
        for idx, row in enumerate(existing_rows[1:], start=2):
            if row and row[0].strip():
                id_to_row_map[row[0].strip()] = idx

        last_sync_ms = get_last_sync_timestamp(metadata_ws)
        if last_sync_ms:
            logging.info("Chế độ chạy: Incremental Sync (Chỉ lấy Deal thay đổi từ lần chạy trước).")
        else:
            logging.info("Chế độ chạy: Full Sync (Lần chạy đầu tiên).")

        # Tải bảng tra cứu Owners và Pipelines
        owners_map = fetch_owners_map()
        pipeline_map, stage_map = fetch_pipelines_map()

        # Tải danh sách Deals
        deals = fetch_hubspot_deals(last_sync_ms)
        stats["read"] = len(deals)

        if not deals:
            logging.info("Không có Deal nào mới hoặc cập nhật kể từ lần sync trước.")
            update_last_sync_timestamp(metadata_ws, sync_start_dt)
            return

        # Tải danh sách Associated Contacts cho các Deals vừa lấy
        deal_ids = [str(d["id"]) for d in deals if d.get("id")]
        deal_contacts_map = fetch_deal_associated_contacts(deal_ids)

        rows_to_append = []
        batch_updates = []

        for deal in deals:
            try:
                formatted_row = format_deal_row(
                    deal, owners_map, pipeline_map, stage_map, deal_contacts_map
                )
                did = formatted_row[0]

                if not did:
                    raise ValueError("Deal không có Deal ID hợp lệ.")

                if did in id_to_row_map:
                    row_num = id_to_row_map[did]
                    batch_updates.append({
                        "range": f"A{row_num}:J{row_num}",
                        "values": [formatted_row]
                    })
                    stats["updated"] += 1
                else:
                    rows_to_append.append(formatted_row)
                    id_to_row_map[did] = -1
                    stats["created"] += 1

            except Exception as row_err:
                stats["errors"] += 1
                logging.error(f"Lỗi xử lý Deal {deal.get('id')}: {row_err}")

        if batch_updates:
            deals_ws.batch_update(batch_updates)
            logging.info(f"Đã cập nhật {len(batch_updates)} Deal trên Google Sheet.")

        if rows_to_append:
            deals_ws.append_rows(rows_to_append, value_input_option="USER_ENTERED")
            logging.info(f"Đã thêm mới {len(rows_to_append)} Deal vào Google Sheet.")

        update_last_sync_timestamp(metadata_ws, sync_start_dt)

    except Exception as e:
        stats["errors"] += 1
        logging.critical(f"Lỗi nghiêm trọng trong quá trình đồng bộ Deals: {e}", exc_info=True)
    finally:
        logging.info(
            f"=== KẾT THÚC SYNC DEALS | Đọc: {stats['read']} | Tạo mới: {stats['created']} | "
            f"Cập nhật: {stats['updated']} | Lỗi: {stats['errors']} ==="
        )


if __name__ == "__main__":
    sync_deals()