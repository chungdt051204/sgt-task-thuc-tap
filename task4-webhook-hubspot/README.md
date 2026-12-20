# HubSpot Contact Webhook to Google Sheets Sync

Hệ thống nhận sự kiện thay đổi Contact gần thời gian thực từ HubSpot qua Webhook, gọi lại HubSpot CRM API để lấy dữ liệu mới nhất và ghi vào Google Sheets.

## Tính năng chính

- **Endpoints:** `POST /hubspot/webhook` (nhận batch sự kiện) và `GET /health` (kiểm tra trạng thái).
- **Bảo mật:** Xác thực chữ ký `X-HubSpot-Signature-v3` / `v1`.
- **Idempotency (Chống trùng):** Lưu vết `eventId` vào `processed_events.json` để bỏ qua các sự kiện gửi trùng lặp.
- **Queue & Retry:** Xử lý bất đồng bộ qua `queue.Queue` giúp API phản hồi `< 50ms`, tự động retry tối đa 3 lần bằng `tenacity` khi gọi HubSpot hoặc Google Sheets API.
- **Fault Tolerance:** Lỗi từ Google Sheets được bắt riêng biệt, đảm bảo server API không bao giờ bị crash.

## Hướng dẫn cài đặt & chạy

1. **Cài đặt dependencies:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```
