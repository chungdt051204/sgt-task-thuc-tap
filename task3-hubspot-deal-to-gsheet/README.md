# HubSpot Deals to Google Sheets Sync

Script Python đồng bộ dữ liệu **Deal** từ HubSpot CRM sang Google Sheets phục vụ Sales/Quản lý theo dõi doanh thu và tiến độ chốt đơn.

## Tính năng chính

- **Pagination & Incremental Sync:** Tự động phân trang qua HubSpot Search API và chỉ đồng bộ các Deal có `hs_lastmodifieddate >= last_sync` lưu tại tab `Metadata`.
- **Upsert chống trùng lặp:** Ánh xạ theo `Deal ID` — tự động cập nhật khi Deal đổi Stage/Amount và thêm mới khi có Deal mới.
- **Tự động giải mã dữ liệu liên kết:** Map `hubspot_owner_id` sang Tên/Email Sales Owner, map `pipeline`/`dealstage` sang tên hiển thị, và truy vấn `Associated Contact` qua Batch Associations API.

## Cài đặt & Chạy

1. Cài đặt thư viện: `pip install -r requirements.txt`
2. Tạo `.env` từ `.env.example`, điền `HUBSPOT_ACCESS_TOKEN` (có scopes `crm.objects.deals.read`, `crm.objects.contacts.read`, `crm.objects.owners.read`) và `GOOGLE_SHEET_ID`.
3. Tạo dữ liệu mẫu (tùy chọn): `python seed_test_deals.py`
4. Chạy đồng bộ: `python sync_deals.py`
