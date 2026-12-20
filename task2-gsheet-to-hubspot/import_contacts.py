import os
import re
import time
import logging
import requests
import gspread
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

# Cấu hình Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("import.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

load_dotenv()

HUBSPOT_TOKEN = os.getenv("HUBSPOT_ACCESS_TOKEN")
SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
CREDS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")
WORKSHEET_NAME = os.getenv("WORKSHEET_NAME", "Contacts")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
RETRY_BACKOFF = float(os.getenv("RETRY_BACKOFF_SECONDS", "2"))

EXPECTED_HEADERS = [
    "firstname",
    "lastname",
    "email",
    "phone",
    "mobilephone",
    "jobtitle",
    "company",
    "website",
    "country",
    "event",
    "event_location",
    "status",
    "hubspot_id",
    "error_message"
]

CONTACT_PROPERTY_FIELDS = [
    "firstname",
    "lastname",
    "email",
    "phone",
    "mobilephone",
    "jobtitle",
    "company",
    "website",
    "country",
    "event",
    "event_location"
]

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def connect_worksheet():
    """Kết nối tới tab Google Sheet chỉ định."""
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = Credentials.from_service_account_file(CREDS_PATH, scopes=scopes)
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_key(SHEET_ID)
    return spreadsheet.worksheet(WORKSHEET_NAME)


def validate_contact_row(row_dict):
    """
    Validate dữ liệu đầu vào trước khi gọi HubSpot API.
    Trả về (is_valid: bool, error_message: str)
    """
    email = row_dict.get("email", "").strip()
    phone = row_dict.get("phone", "").strip()
    firstname = row_dict.get("firstname", "").strip()
    lastname = row_dict.get("lastname", "").strip()

    if not email and not phone:
        return False, "Thiếu cả email và phone (bắt buộc có ít nhất 1 trường định danh)."

    if email and not EMAIL_REGEX.match(email):
        return False, f"Email không đúng định dạng: '{email}'."

    if phone:
        digits_only = re.sub(r"\D", "", phone)
        if len(digits_only) < 7 or len(digits_only) > 15:
            return False, f"Số điện thoại không hợp lệ: '{phone}'."

    if not firstname and not lastname:
        return False, "Thiếu cả firstname và lastname."

    return True, ""


def hubspot_request_with_retry(method, url, json_payload=None):
    """
    Gửi HTTP request tới HubSpot API kèm cơ chế Retry (Exponential Backoff)
    cho các lỗi tạm thời (429, 5xx, lỗi kết nối).
    """
    headers = {
        "Authorization": f"Bearer {HUBSPOT_TOKEN}",
        "Content-Type": "application/json"
    }

    last_exception = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.request(
                method=method,
                url=url,
                headers=headers,
                json=json_payload,
                timeout=20
            )

            # Retry nếu gặp Rate Limit (429) hoặc lỗi server HubSpot (5xx)
            if response.status_code == 429 or response.status_code >= 500:
                wait_time = RETRY_BACKOFF * (2 ** (attempt - 1))
                logging.warning(
                    f"HubSpot trả về HTTP {response.status_code} (lần {attempt}/{MAX_RETRIES}). "
                    f"Thử lại sau {wait_time}s..."
                )
                time.sleep(wait_time)
                continue

            # Các lỗi client 4xx khác (400, 401, 403, 409...) không retry mà trả về lỗi ngay
            if not response.ok:
                try:
                    err_detail = response.json().get("message", response.text)
                except Exception:
                    err_detail = response.text
                raise RuntimeError(f"HTTP {response.status_code}: {err_detail}")

            return response.json()

        except (requests.ConnectionError, requests.Timeout) as net_err:
            last_exception = net_err
            wait_time = RETRY_BACKOFF * (2 ** (attempt - 1))
            logging.warning(
                f"Lỗi kết nối mạng (lần {attempt}/{MAX_RETRIES}): {net_err}. "
                f"Thử lại sau {wait_time}s..."
            )
            time.sleep(wait_time)

    if last_exception:
        raise RuntimeError(f"Hết {MAX_RETRIES} lần retry do lỗi mạng: {last_exception}")
    raise RuntimeError(f"Hết {MAX_RETRIES} lần retry do HubSpot API quá tải/lỗi server.")


def search_hubspot_contact(email, phone):
    """
    Tìm Contact trên HubSpot:
    - Ưu tiên tìm theo email nếu có email.
    - Nếu không có email, tìm theo phone.
    Trả về contact_id (str) nếu tìm thấy, ngược lại trả về None.
    """
    url = "https://api.hubapi.com/crm/v3/objects/contacts/search"

    if email:
        prop_name, prop_val = "email", email
    elif phone:
        prop_name, prop_val = "phone", phone
    else:
        return None

    payload = {
        "filterGroups": [
            {
                "filters": [
                    {
                        "propertyName": prop_name,
                        "operator": "EQ",
                        "value": prop_val
                    }
                ]
            }
        ],
        "properties": ["email", "phone"],
        "limit": 1
    }

    data = hubspot_request_with_retry("POST", url, json_payload=payload)
    results = data.get("results", [])
    if results:
        return str(results[0]["id"])
    return None


def create_hubspot_contact(properties):
    """Tạo Contact mới trên HubSpot và trả về HubSpot ID."""
    url = "https://api.hubapi.com/crm/v3/objects/contacts"
    data = hubspot_request_with_retry("POST", url, json_payload={"properties": properties})
    return str(data["id"])


def update_hubspot_contact(contact_id, properties):
    """Cập nhật Contact đã tồn tại trên HubSpot."""
    url = f"https://api.hubapi.com/crm/v3/objects/contacts/{contact_id}"
    data = hubspot_request_with_retry("PATCH", url, json_payload={"properties": properties})
    return str(data["id"])


def build_properties_payload(row_dict):
    """Chỉ lấy các field có giá trị để tránh ghi đè dữ liệu cũ bằng chuỗi rỗng."""
    props = {}
    for field in CONTACT_PROPERTY_FIELDS:
        val = row_dict.get(field, "").strip()
        if val != "":
            props[field] = val
    return props


def import_contacts():
    stats = {"scanned": 0, "processed": 0, "created": 0, "updated": 0, "errors": 0}
    logging.info("=== BẮT ĐẦU IMPORT CONTACT TỪ GOOGLE SHEET VÀO HUBSPOT ===")

    try:
        ws = connect_worksheet()
        all_values = ws.get_all_values()

        if len(all_values) < 2:
            logging.info("Sheet chưa có dữ liệu khách hàng để xử lý.")
            return

        headers = [h.strip().lower() for h in all_values[0]]

        # Đảm bảo cột status, hubspot_id, error_message tồn tại trên header
        for required_col in ["status", "hubspot_id", "error_message"]:
            if required_col not in headers:
                raise ValueError(f"Thiếu cột bắt buộc '{required_col}' trên dòng header của Google Sheet.")

        col_idx_status = headers.index("status") + 1
        col_idx_id = headers.index("hubspot_id") + 1
        col_idx_err = headers.index("error_message") + 1

        # Hàm đổi số thứ tự cột sang chữ cái Excel/Sheet (1 -> A, 12 -> L, ...)
        def col_letter(n):
            string = ""
            while n > 0:
                n, remainder = divmod(n - 1, 26)
                string = chr(65 + remainder) + string
            return string

        status_col_let = col_letter(col_idx_status)
        id_col_let = col_letter(col_idx_id)
        err_col_let = col_letter(col_idx_err)

        sheet_updates = []

        for row_num, row_vals in enumerate(all_values[1:], start=2):
            stats["scanned"] += 1
            # Pad thêm chuỗi rỗng nếu dòng ngắn hơn header
            padded_vals = row_vals + [""] * (len(headers) - len(row_vals))
            row_dict = dict(zip(headers, padded_vals))

            current_status = row_dict.get("status", "").strip().upper()
            if current_status != "NEW":
                continue

            stats["processed"] += 1
            email = row_dict.get("email", "").strip()
            phone = row_dict.get("phone", "").strip()
            existing_sheet_id = row_dict.get("hubspot_id", "").strip()

            # 1. Validate dữ liệu
            is_valid, err_msg = validate_contact_row(row_dict)
            if not is_valid:
                stats["errors"] += 1
                logging.warning(f"Dòng {row_num} lỗi validation: {err_msg}")
                sheet_updates.append({"range": f"{status_col_let}{row_num}", "values": [["ERROR"]]})
                sheet_updates.append({"range": f"{err_col_let}{row_num}", "values": [[err_msg]]})
                continue

            # 2. Thực thi tìm kiếm & Create/Update trên HubSpot
            try:
                props = build_properties_payload(row_dict)
                target_id = existing_sheet_id or search_hubspot_contact(email, phone)

                if target_id:
                    updated_id = update_hubspot_contact(target_id, props)
                    stats["updated"] += 1
                    logging.info(f"Dòng {row_num}: Đã UPDATE Contact ID={updated_id} ({email or phone})")
                    sheet_updates.append({"range": f"{status_col_let}{row_num}", "values": [["UPDATED"]]})
                    sheet_updates.append({"range": f"{id_col_let}{row_num}", "values": [[updated_id]]})
                    sheet_updates.append({"range": f"{err_col_let}{row_num}", "values": [[""]]})
                else:
                    created_id = create_hubspot_contact(props)
                    stats["created"] += 1
                    logging.info(f"Dòng {row_num}: Đã CREATE Contact ID={created_id} ({email or phone})")
                    sheet_updates.append({"range": f"{status_col_let}{row_num}", "values": [["SUCCESS"]]})
                    sheet_updates.append({"range": f"{id_col_let}{row_num}", "values": [[created_id]]})
                    sheet_updates.append({"range": f"{err_col_let}{row_num}", "values": [[""]]})

            except Exception as api_err:
                stats["errors"] += 1
                err_text = str(api_err)
                logging.error(f"Dòng {row_num}: Lỗi khi gọi HubSpot API -> {err_text}")
                sheet_updates.append({"range": f"{status_col_let}{row_num}", "values": [["ERROR"]]})
                sheet_updates.append({"range": f"{err_col_let}{row_num}", "values": [[err_text]]})

        # Ghi toàn bộ kết quả cập nhật status, hubspot_id, error_message lên Sheet
        if sheet_updates:
            ws.batch_update(sheet_updates)
            logging.info(f"Đã cập nhật trạng thái cho {stats['processed']} dòng trên Google Sheet.")
        else:
            logging.info("Không tìm thấy dòng nào có status = NEW.")

    except Exception as e:
        logging.critical(f"Lỗi hệ thống nghiêm trọng: {e}", exc_info=True)
    finally:
        logging.info(
            f"=== KẾT THÚC IMPORT | Quét: {stats['scanned']} | Xử lý (NEW): {stats['processed']} | "
            f"Tạo mới (SUCCESS): {stats['created']} | Cập nhật (UPDATED): {stats['updated']} | "
            f"Lỗi (ERROR): {stats['errors']} ==="
        )


if __name__ == "__main__":
    import_contacts()