# Google Sheets to HubSpot Contacts Importer

Script Python tự động đọc danh sách khách hàng tiềm năng do đội ngũ Sales nhập trên **Google Sheets** và đồng bộ (Create / Update) vào **HubSpot CRM**.

## Tính năng chính

- **Lọc trạng thái thông minh:** Chỉ xử lý các dòng có `status = NEW`.
- **Validation dữ liệu:** Kiểm tra định dạng email, độ dài số điện thoại và yêu cầu bắt buộc có thông tin định danh/họ tên trước khi gọi API.
- **Deduplicate & Upsert:** Tìm kiếm Contact trên HubSpot theo `email` (ưu tiên) hoặc `phone` (nếu thiếu email). Cập nhật (`UPDATED`) nếu đã tồn tại, tạo mới (`SUCCESS`) nếu chưa có.
- **Đồng bộ ngược trạng thái:** Ghi nhận `status`, `hubspot_id` và `error_message` trực tiếp về từng dòng trên Google Sheet.
- **Cơ chế Retry:** Tự động thử lại với Exponential Backoff khi gặp lỗi giới hạn tốc độ (`HTTP 429`) hoặc sự cố mạng/server tạm thời (`5xx`).

## Hướng dẫn cài đặt & chạy

1. Tạo 2 Contact Custom Properties trên HubSpot có internal name là `event` và `event_location`.
2. Cài đặt thư viện:
   ```bash
   pip install -r requirements.txt
   ```
