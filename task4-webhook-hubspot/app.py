import os
import json
import time
import hmac
import hashlib
import base64
import logging
import queue
import threading
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
import gspread
from google.oauth2.service_account import Credentials
from flask import Flask, request, jsonify
from dotenv import load_dotenv
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

# 1. Cấu hình biến môi trường & Logging
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("webhook.log", encoding="utf-8")
    ]
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

HUBSPOT_ACCESS_TOKEN = os.getenv("HUBSPOT_ACCESS_TOKEN", "")
HUBSPOT_CLIENT_SECRET = os.getenv("HUBSPOT_CLIENT_SECRET", "")
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")
GOOGLE_CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
VERIFY_SIGNATURE = os.getenv("VERIFY_SIGNATURE", "true").lower() == "true"

PROCESSED_FILE = "processed_events.json"
event_queue = queue.Queue()
lock = threading.Lock()


# 2. Quản lý chống trùng Event ID (Idempotency)
def load_processed_events() -> set:
    if os.path.exists(PROCESSED_FILE):
        try:
            with open(PROCESSED_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()


def save_processed_event(event_id: str, processed_set: set):
    with lock:
        processed_set.add(event_id)
        # Giữ tối đa 5000 event gần nhất để tránh phình file
        recent_events = list(processed_set)[-5000:]
        with open(PROCESSED_FILE, "w", encoding="utf-8") as f:
            json.dump(recent_events, f)


processed_events = load_processed_events()


# 3. Validate chữ ký Webhook từ HubSpot (v3 & v1)
def verify_hubspot_signature(req) -> bool:
    if not VERIFY_SIGNATURE:
        return True

    if not HUBSPOT_CLIENT_SECRET:
        logger.warning("HUBSPOT_CLIENT_SECRET chưa được cấu hình!")
        return False

    raw_body = req.get_data(as_text=True)

    # Kiểm tra Signature v3 (Chuẩn mới của HubSpot)
    sig_v3 = req.headers.get("X-HubSpot-Signature-v3")
    timestamp = req.headers.get("X-HubSpot-Request-Timestamp")
    if sig_v3 and timestamp:
        # Chống Replay Attack (quá 5 phút)
        try:
            if abs(time.time() * 1000 - int(timestamp)) > 300000:
                logger.warning("Request timestamp quá hạn (> 5 phút).")
                return False
        except ValueError:
            return False

        # Lưu ý: Nếu chạy sau reverse proxy (ngrok), dùng X-Forwarded-Proto và Host
        proto = req.headers.get("X-Forwarded-Proto", req.scheme)
        host = req.headers.get("Host", req.host)
        full_uri = f"{proto}://{host}{req.full_path}".rstrip("?")

        source_string = f"{req.method}{full_uri}{raw_body}{timestamp}"
        hashed = hmac.new(
            HUBSPOT_CLIENT_SECRET.encode("utf-8"),
            source_string.encode("utf-8"),
            hashlib.sha256
        ).digest()
        expected_sig = base64.b64encode(hashed).decode("utf-8")
        return hmac.compare_digest(expected_sig, sig_v3)

    # Fallback kiểm tra Signature v1
    sig_v1 = req.headers.get("X-HubSpot-Signature")
    if sig_v1:
        source_string = f"{HUBSPOT_CLIENT_SECRET}{raw_body}"
        expected_sig = hashlib.sha256(source_string.encode("utf-8")).hexdigest()
        return hmac.compare_digest(expected_sig, sig_v1)

    return False


# 4. Gọi HubSpot API lấy dữ liệu Contact mới nhất (Có Retry)
@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(requests.RequestException),
    reraise=True
)
def fetch_hubspot_contact(contact_id: str) -> dict:
    url = f"https://api.hubapi.com/crm/v3/objects/contacts/{contact_id}"
    headers = {
        "Authorization": f"Bearer {HUBSPOT_ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    params = {
        "properties": "email,firstname,lastname,phone,lifecyclestage"
    }
    response = requests.get(url, headers=headers, params=params, timeout=10)
    response.raise_for_status()
    return response.json().get("properties", {})


# 5. Ghi dữ liệu vào Google Sheet (Có Retry & Cô lập lỗi)
def get_google_sheet():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = Credentials.from_service_account_file(GOOGLE_CREDENTIALS_FILE, scopes=scopes)
    client = gspread.authorize(creds)
    return client.open_by_key(GOOGLE_SHEET_ID).sheet1


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    reraise=True
)
def append_row_to_sheet(row_data: list):
    sheet = get_google_sheet()
    sheet.append_row(row_data, value_input_option="USER_ENTERED")


# 6. Worker chạy nền xử lý Queue
def queue_worker():
    logger.info("Background queue worker đã khởi động.")
    while True:
        event = event_queue.get()
        if event is None:
            break

        event_id = str(event.get("eventId"))
        object_id = str(event.get("objectId"))
        property_name = event.get("propertyName", "N/A")
        property_value = event.get("propertyValue", "")
        occurred_at_ms = event.get("occurredAt")

        # Chuyển timestamp ms sang ISO 8601
        if occurred_at_ms:
            ts_str = datetime.fromtimestamp(occurred_at_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        else:
            ts_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

        try:
            logger.info(f"[Worker] Đang xử lý event_id={event_id} | contact_id={object_id} | prop={property_name}")

            # Bước A: Gọi HubSpot API lấy dữ liệu Contact mới nhất
            contact_props = {}
            try:
                contact_props = fetch_hubspot_contact(object_id)
            except Exception as hs_err:
                logger.error(f"[HubSpot API Error] Không lấy được chi tiết contact {object_id}: {hs_err}")

            email = contact_props.get("email", "")
            full_name = f"{contact_props.get('firstname', '')} {contact_props.get('lastname', '')}".strip()

            # Bước B: Cập nhật Google Sheet (Bắt lỗi riêng để không làm crash worker/API)
            row = [
                event_id,
                object_id,
                property_name,
                str(property_value),
                email,
                full_name,
                ts_str
            ]
            try:
                append_row_to_sheet(row)
                save_processed_event(event_id, processed_events)
                logger.info(f"[Success] Đã ghi event_id={event_id} vào Google Sheet.")
            except Exception as sheet_err:
                logger.error(f"[Google Sheet Error] Lỗi khi ghi Sheet cho event_id={event_id}: {sheet_err}")

        except Exception as e:
            logger.exception(f"[Worker Unexpected Error] Lỗi không xác định với event_id={event_id}: {e}")
        finally:
            event_queue.task_done()


# Khởi chạy thread worker ngay khi load app
worker_thread = threading.Thread(target=queue_worker, daemon=True)
worker_thread.start()


# 7. Các Endpoints của API
@app.route("/health", methods=["GET"])
def health_check():
    return jsonify({
        "status": "healthy",
        "queue_size": event_queue.qsize(),
        "processed_count": len(processed_events),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }), 200


@app.route("/hubspot/webhook", methods=["POST"])
def hubspot_webhook():
    # Bước 1: Validate chữ ký bảo mật
    if not verify_hubspot_signature(request):
        logger.warning("Từ chối request: Chữ ký HubSpot không hợp lệ.")
        return jsonify({"error": "Invalid signature"}), 401

    # Bước 2: Validate định dạng JSON payload
    payload = request.get_json(silent=True)
    if not payload or not isinstance(payload, list):
        logger.warning("Từ chối request: Payload không phải mảng JSON hợp lệ.")
        return jsonify({"error": "Invalid payload format, expected JSON array"}), 400

    accepted_count = 0
    duplicate_count = 0

    # Bước 3: Lọc trùng & Đẩy vào Queue
    for event in payload:
        event_id = str(event.get("eventId", ""))
        if not event_id:
            continue

        if event_id in processed_events:
            duplicate_count += 1
            logger.info(f"[Duplicate] Bỏ qua event_id={event_id} đã xử lý trước đó.")
            continue

        event_queue.put(event)
        accepted_count += 1

    logger.info(f"Nhận webhook batch: {accepted_count} queued, {duplicate_count} duplicates.")
    return jsonify({
        "message": "Webhook received",
        "queued": accepted_count,
        "duplicates_skipped": duplicate_count
    }), 200


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)