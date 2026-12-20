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
        logging.FileHandler("sync.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

load_dotenv()

HUBSPOT_TOKEN = os.getenv("HUBSPOT_ACCESS_TOKEN")
SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
CREDS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")
CONTACTS_TAB = os.getenv("CONTACTS_WORKSHEET_NAME", "Contacts")
METADATA_TAB = os.getenv("METADATA_WORKSHEET_NAME", "Metadata")

# Danh sách các fields cần lấy từ HubSpot API
HUBSPOT_PROPERTIES = [
    "firstname",
    "lastname",
    "email",
    "phone",
    "mobilephone",
    "company",
    "jobtitle",
    "website",
    "country",
    "lifecyclestage",
    "createdate",
    "lastmodifieddate"
]

# Header chuẩn trên Google Sheet
SHEET_HEADERS = [
    "HubSpot Contact ID",
    "First Name",
    "Last Name",
    "Email",
    "Phone",
    "Mobile Phone",
    "Company",
    "Job Title",
    "Website",
    "Country",
    "Lifecycle Stage",
    "Create Date",
    "Last Modified Date"
]


def connect_google_sheets():
    """Kết nối tới Google Sheets bằng Service Account."""
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = Credentials.from_service_account_file(CREDS_PATH, scopes=scopes)
    client = gspread.authorize(creds)
    return client.open_by_key(SHEET_ID)


def get_or_create_worksheet(spreadsheet, title, headers=None):
    """Lấy worksheet theo tên, nếu chưa có thì tự động tạo mới."""
    try:
        ws = spreadsheet.worksheet(title)
    except gspread.WorksheetNotFound:
        logging.info(f"Không tìm thấy tab '{title}', đang tạo mới...")
        ws = spreadsheet.add_worksheet(title=title, rows=1000, cols=20)
        if headers:
            ws.append_row(headers)
    return ws


def get_last_sync_timestamp(metadata_ws):
    """Đọc mốc thời gian last_sync (dạng epoch milliseconds) từ tab Metadata."""
    records = metadata_ws.get_all_values()
    if len(records) < 2:
        metadata_ws.clear()
        metadata_ws.append_row(["key", "last_sync_iso", "last_sync_epoch_ms"])
        return None

    for row in records[1:]:
        if row and row[0] == "contacts_sync" and len(row) >= 3 and row[2].isdigit():
            logging.info(f"Tìm thấy mốc last_sync trước đó: {row[1]} ({row[2]} ms)")
            return int(row[2])
    return None


def update_last_sync_timestamp(metadata_ws, sync_start_dt):
    """Cập nhật mốc thời gian bắt đầu phiên sync vào tab Metadata."""
    iso_str = sync_start_dt.isoformat()
    epoch_ms = str(int(sync_start_dt.timestamp() * 1000))

    records = metadata_ws.get_all_values()
    row_index = None
    for idx, row in enumerate(records, start=1):
        if row and row[0] == "contacts_sync":
            row_index = idx
            break

    new_row = ["contacts_sync", iso_str, epoch_ms]
    if row_index:
        metadata_ws.update(range_name=f"A{row_index}:C{row_index}", values=[new_row])
    else:
        metadata_ws.append_row(new_row)
    logging.info(f"Đã cập nhật last_sync mới: {iso_str}")


def fetch_hubspot_contacts(last_sync_ms=None):
    """
    Gọi HubSpot CRM Search API có hỗ trợ Pagination.
    Nếu có last_sync_ms, chỉ lấy các contact có lastmodifieddate >= last_sync_ms.
    """
    url = "https://api.hubapi.com/crm/v3/objects/contacts/search"
    headers = {
        "Authorization": f"Bearer {HUBSPOT_TOKEN}",
        "Content-Type": "application/json"
    }

    all_contacts = []
    after = None

    while True:
        payload = {
            "properties": HUBSPOT_PROPERTIES,
            "limit": 100,
            "sorts": [{"propertyName": "lastmodifieddate", "direction": "ASCENDING"}]
        }

        if last_sync_ms:
            payload["filterGroups"] = [
                {
                    "filters": [
                        {
                            "propertyName": "lastmodifieddate",
                            "operator": "GTE",
                            "value": str(last_sync_ms)
                        }
                    ]
                }
            ]

        if after:
            payload["after"] = after

        response = requests.post(url, headers=headers, json=payload, timeout=30)

        # Xử lý Rate Limit (429) của HubSpot nếu dữ liệu quá lớn
        if response.status_code == 429:
            logging.warning("Chạm giới hạn rate limit HubSpot API, tạm nghỉ 5 giây...")
            time.sleep(5)
            continue

        response.raise_for_status()
        data = response.json()

        results = data.get("results", [])
        all_contacts.extend(results)
        logging.info(f"Đã tải trang dữ liệu: +{len(results)} contacts (Tổng tạm tính: {len(all_contacts)})")

        paging = data.get("paging", {})
        next_page = paging.get("next", {})
        after = next_page.get("after")

        if not after:
            break

    return all_contacts


def format_contact_row(contact):
    """Chuẩn hóa dữ liệu contact từ JSON HubSpot thành 1 dòng trên Google Sheet."""
    contact_id = str(contact.get("id", "")).strip()
    props = contact.get("properties") or {}

    def clean(val):
        return str(val).strip() if val is not None else ""

    email = clean(props.get("email"))
    phone = clean(props.get("phone"))
    mobile = clean(props.get("mobilephone"))

    # Cảnh báo nhẹ nếu contact thiếu thông tin liên hệ chính
    if not email and not phone and not mobile:
        logging.warning(f"Contact ID {contact_id} thiếu cả Email lẫn Số điện thoại.")

    return [
        contact_id,
        clean(props.get("firstname")),
        clean(props.get("lastname")),
        email,
        phone,
        mobile,
        clean(props.get("company")),
        clean(props.get("jobtitle")),
        clean(props.get("website")),
        clean(props.get("country")),
        clean(props.get("lifecyclestage")),
        clean(props.get("createdate")),
        clean(props.get("lastmodifieddate"))
    ]


def sync_contacts():
    stats = {"read": 0, "created": 0, "updated": 0, "errors": 0}
    sync_start_dt = datetime.now(timezone.utc)

    logging.info("=== BẮT ĐẦU ĐỒNG BỘ HUBSPOT CONTACTS -> GOOGLE SHEET ===")

    try:
        spreadsheet = connect_google_sheets()
        contacts_ws = get_or_create_worksheet(spreadsheet, CONTACTS_TAB, SHEET_HEADERS)
        metadata_ws = get_or_create_worksheet(spreadsheet, METADATA_TAB)

        # Kiểm tra header của tab Contacts
        existing_rows = contacts_ws.get_all_values()
        if not existing_rows:
            contacts_ws.append_row(SHEET_HEADERS)
            existing_rows = [SHEET_HEADERS]

        # Tạo bản đồ ánh xạ {hubspot_contact_id: row_index_on_sheet} để tránh duplicate
        id_to_row_map = {}
        for idx, row in enumerate(existing_rows[1:], start=2):
            if row and row[0].strip():
                id_to_row_map[row[0].strip()] = idx

        # Lấy mốc thời gian sync gần nhất (Incremental Sync)
        last_sync_ms = get_last_sync_timestamp(metadata_ws)
        if last_sync_ms:
            logging.info("Chế độ chạy: Incremental Sync (Chỉ lấy Contact thay đổi từ lần chạy trước).")
        else:
            logging.info("Chế độ chạy: Full Sync (Lần chạy đầu tiên, lấy toàn bộ Contact).")

        # Tải dữ liệu từ HubSpot
        contacts = fetch_hubspot_contacts(last_sync_ms)
        stats["read"] = len(contacts)

        if not contacts:
            logging.info("Không có Contact nào mới hoặc cập nhật kể từ lần sync trước.")
            update_last_sync_timestamp(metadata_ws, sync_start_dt)
            return

        rows_to_append = []
        batch_updates = []

        for contact in contacts:
            try:
                formatted_row = format_contact_row(contact)
                cid = formatted_row[0]

                if not cid:
                    raise ValueError("Contact không có HubSpot ID hợp lệ.")

                if cid in id_to_row_map:
                    # Contact đã tồn tại -> Chuẩn bị cập nhật đúng dòng đó
                    row_num = id_to_row_map[cid]
                    batch_updates.append({
                        "range": f"A{row_num}:M{row_num}",
                        "values": [formatted_row]
                    })
                    stats["updated"] += 1
                else:
                    # Contact mới -> Chuẩn bị append
                    rows_to_append.append(formatted_row)
                    # Đánh dấu ngay vào map để tránh trường hợp API trả về trùng ID trong cùng 1 lần chạy
                    id_to_row_map[cid] = -1
                    stats["created"] += 1

            except Exception as row_err:
                stats["errors"] += 1
                logging.error(f"Lỗi xử lý contact {contact.get('id')}: {row_err}")

        # Thực thi ghi dữ liệu lên Google Sheet theo lô (Batch) để tối ưu tốc độ & API quota
        if batch_updates:
            contacts_ws.batch_update(batch_updates)
            logging.info(f"Đã cập nhật {len(batch_updates)} dòng trên Google Sheet.")

        if rows_to_append:
            contacts_ws.append_rows(rows_to_append, value_input_option="USER_ENTERED")
            logging.info(f"Đã thêm mới {len(rows_to_append)} dòng vào Google Sheet.")

        # Lưu mốc last_sync mới
        update_last_sync_timestamp(metadata_ws, sync_start_dt)

    except Exception as e:
        stats["errors"] += 1
        logging.critical(f"Lỗi nghiêm trọng trong quá trình đồng bộ: {e}", exc_info=True)
    finally:
        logging.info(
            f"=== KẾT THÚC SYNC | Đọc: {stats['read']} | Tạo mới: {stats['created']} | "
            f"Cập nhật: {stats['updated']} | Lỗi: {stats['errors']} ==="
        )


if __name__ == "__main__":
    sync_contacts()