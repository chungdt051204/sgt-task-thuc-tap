import os
import gspread
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

load_dotenv()

SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
CREDS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")
WORKSHEET_NAME = os.getenv("WORKSHEET_NAME", "Contacts")

HEADERS = [
    "firstname", "lastname", "email", "phone", "mobilephone",
    "jobtitle", "company", "website", "country", "event",
    "event_location", "status", "hubspot_id", "error_message"
]

SAMPLE_ROWS = [
    # Case 1: Khách hàng mới hoàn chỉnh -> Kỳ vọng: SUCCESS + có hubspot_id
    ["Minh", "Hoang", "minh.hoang.sales@example.com", "0909111222", "0909111222",
     "CTO", "TechViet Corp", "https://techviet.vn", "Vietnam", "Tech Summit 2026", "Ho Chi Minh City", "NEW", "", ""],

    # Case 2: Khách hàng mới không có email, chỉ có phone -> Kỳ vọng: Tìm theo phone, tạo mới SUCCESS
    ["Lan", "Pham Thi", "", "0912345678", "",
     "Purchasing Manager", "Saigon Foods", "https://saigonfoods.vn", "Vietnam", "F&B Expo", "Hanoi", "NEW", "", ""],

    # Case 3: Trùng email với Case 1 nhưng đổi jobtitle và event -> Kỳ vọng: Tìm thấy theo email, UPDATE trên HubSpot -> UPDATED
    ["Minh", "Hoang", "minh.hoang.sales@example.com", "0909111222", "",
     "CEO & Founder", "TechViet Corp", "https://techviet.vn", "Vietnam", "AI Conference", "Da Nang", "NEW", "", ""],

    # Case 4: Lỗi validation (sai định dạng email) -> Kỳ vọng: ERROR + ghi error_message
    ["Tuan", "Vo", "tuan.vo-sai-email", "0988111333", "",
     "Developer", "Indie Studio", "", "Vietnam", "DevDay", "HCMC", "NEW", "", ""],

    # Case 5: Lỗi validation (thiếu cả email lẫn phone) -> Kỳ vọng: ERROR + ghi error_message
    ["Huong", "Le", "", "", "",
     "HR Manager", "Global HR", "", "Vietnam", "HR Tech", "HCMC", "NEW", "", ""],

    # Case 6: Dòng đã xử lý trước đó (status = DONE) -> Kỳ vọng: Bỏ qua không xử lý
    ["Nam", "Do", "nam.do@example.com", "0977888999", "",
     "Director", "Nam Do Co", "", "Vietnam", "Startup Fest", "HCMC", "DONE", "999999", ""]
]


def setup_sheet():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = Credentials.from_service_account_file(CREDS_PATH, scopes=scopes)
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_key(SHEET_ID)

    try:
        ws = spreadsheet.worksheet(WORKSHEET_NAME)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=WORKSHEET_NAME, rows=500, cols=20)

    ws.clear()
    ws.append_row(HEADERS)
    ws.append_rows(SAMPLE_ROWS, value_input_option="USER_ENTERED")
    print(f"Đã khởi tạo thành công {len(SAMPLE_ROWS)} dòng dữ liệu test trên tab '{WORKSHEET_NAME}'.")


if __name__ == "__main__":
    setup_sheet()