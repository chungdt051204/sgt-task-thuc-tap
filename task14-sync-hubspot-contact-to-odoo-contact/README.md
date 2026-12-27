# HubSpot Contact to Odoo `res.partner` Sync

Pipeline đồng bộ dữ liệu Contact từ HubSpot CRM sang Odoo (`res.partner`) qua XML-RPC, hỗ trợ incremental sync theo thời gian chỉnh sửa và chống trùng lặp theo thứ tự ưu tiên:

`x_hubspot_contact_id` -> `email` -> `phone`

## Yêu cầu trước khi chạy

1. **Odoo custom field:** Bật Developer Mode trên Odoo và tạo field `x_hubspot_contact_id` trên model `res.partner` (kiểu `Char`, bật `Index`, không cần addon custom nếu tạo trực tiếp trên giao diện).
2. **HubSpot token:** Private App / Access Token có quyền đọc Contact (`crm.objects.contacts.read`).
3. **Python dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
4. **Cấu hình môi trường:** Tạo file `.env` từ `.env.example` và điền thông tin kết nối HubSpot, Odoo, `SYNC_STATE_FILE`, `SYNC_BUFFER_MINUTES`.

## Cấu trúc thư mục

```text
hubspot-to-odoo-contacts/
├── .env.example
├── .gitignore
├── config.py
├── normalizer.py
├── hubspot_client.py
├── odoo_client.py
├── sync_contacts.py
├── state.json
├── requirements.txt
└── README.md
```

## Field Mapping (`HubSpot Contact` -> `Odoo res.partner`)

| HubSpot Property              | Odoo `res.partner` Field | Chuẩn hóa / Xử lý                                |
| ----------------------------- | ------------------------ | ------------------------------------------------ |
| `hs_object_id` / `HubSpot ID` | `x_hubspot_contact_id`   | Khóa đối chiếu ưu tiên 1                         |
| `firstname` + `lastname`      | `name`                   | Ghép họ tên, fallback `email`                    |
| `email`                       | `email`                  | `strip().lower()` (khóa ưu tiên 2)               |
| `phone`                       | `phone`                  | Chuẩn hóa `84...` -> `0...` (khóa ưu tiên 3)     |
| `mobilephone`                 | `mobile`                 | Chuẩn hóa `84...` -> `0...`                      |
| `jobtitle`                    | `function`               | `strip()`                                        |
| `website`                     | `website`                | Thêm `https://` nếu thiếu scheme                 |
| `country`                     | `country_id`             | Tra `res.country` theo tên hoặc mã quốc gia      |
| `lastmodifieddate`            | `state.json`             | Mốc incremental sync (kèm `SYNC_BUFFER_MINUTES`) |

## Hướng dẫn chạy & Demo

- **Chạy lần đầu (full sync):**
  ```bash
  python sync_contacts.py --full
  ```
- **Chạy incremental (chỉ lấy bản ghi đổi sau `last_sync_utc` trừ buffer):**
  ```bash
  python sync_contacts.py
  ```

## Test Cases kiểm thử

1. **Tạo mới (Full sync):** Chạy `--full` với contact mới trên HubSpot -> tạo `res.partner` mới và lưu `x_hubspot_contact_id`.
2. **Match theo `x_hubspot_contact_id`:** Đổi `email` trên HubSpot rồi chạy lại -> cập nhật bản ghi cũ (`updated`), không tạo duplicate.
3. **Match theo `email`:** Có sẵn `res.partner` cùng `email` nhưng chưa có `x_hubspot_contact_id` -> khớp qua `email`, cập nhật và gắn `x_hubspot_contact_id`.
4. **Match theo `phone`:** Số `+84...` trên HubSpot khớp với `0...` ở Odoo -> chuẩn hóa và cập nhật đúng bản ghi.
5. **Incremental sync:** Sửa 1 trường trên HubSpot sau mốc `state.json`, chạy không cờ `--full` -> chỉ xử lý bản ghi thay đổi và cập nhật `last_sync_utc`.
