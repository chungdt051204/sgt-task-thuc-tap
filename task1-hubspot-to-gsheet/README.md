# HubSpot Contacts to Google Sheets Sync

Script Python tự động đồng bộ danh sách Contact từ **HubSpot CRM** sang **Google Sheets** phục vụ đội ngũ Sales/Marketing theo dõi, hỗ trợ **Incremental Sync** (chỉ đồng bộ các bản ghi thay đổi từ lần chạy gần nhất).

## Tính năng chính

- **Pagination:** Tự động phân trang qua HubSpot CRM Search API (`limit=100`, duyệt cursor `after`).
- **Upsert (Không trùng lặp):** Kiểm tra theo `HubSpot Contact ID` — tự động cập nhật (Update) nếu đã tồn tại và thêm mới (Append) nếu chưa có.
- **Incremental Sync:** Lưu trạng thái `last_sync` tại tab `Metadata` trên Google Sheet để lọc theo `lastmodifieddate` ở các lần chạy tiếp theo.
- **Xử lý ngoại lệ & Logging:** An toàn với các trường bị thiếu (Email, Phone), tự động chờ khi gặp Rate Limit (HTTP 429) và xuất thống kê chi tiết ra console lẫn file `sync.log`.

## Cài đặt & Sử dụng

1. **Cài đặt thư viện:**
   ```bash
   pip install -r requirements.txt
   ```
