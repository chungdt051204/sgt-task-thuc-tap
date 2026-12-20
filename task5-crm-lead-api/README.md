# Odoo 19 CRM Lead Sync via XML-RPC

Script Python đồng bộ dữ liệu từ file CSV vào model `crm.lead` trên **Odoo 19** thông qua XML-RPC (`xmlrpc.client`), hỗ trợ tạo mới, cập nhật theo `x_deal_id` và chống trùng lặp bản ghi.

## 1. Cấu trúc thư mục

```text
task5-crm-lead-api/
├── config.py          # Cấu hình URL, Database, tài khoản đăng nhập Odoo
├── create_lead.py     # Script đọc CSV và đồng bộ tạo/cập nhật crm.lead
├── sample_deals.csv   # Dữ liệu mẫu đầu vào
└── README.md
```

## 2. Yêu cầu trước khi chạy

* Stack **Odoo 19** đang chạy (ví dụ qua Docker Desktop tại `http://localhost:8070`) và module **CRM** (`crm`) đã được kích hoạt trên database mục tiêu (ví dụ `sgt_odoo_01`).
* Tài khoản Odoo cấu hình trong `config.py` có quyền truy cập và thao tác trên `crm.lead`.
* Python 3.x (sử dụng thư viện chuẩn `csv`, `pathlib`, `xmlrpc.client`).
* Đã tạo 3 custom field kiểu **Char** trên model `crm.lead` qua **Settings > Technical > Database Structure > Fields** (khi bật Developer Mode `debug=1`):
  * `x_event` (Char) — Tên sự kiện
  * `x_event_location` (Char) — Địa điểm sự kiện
  * `x_deal_id` (Char) — Mã Deal dùng để đối chiếu trùng lặp và cập nhật

## 3. Cấu hình (`config.py`)

Kiểm tra và cập nhật thông tin kết nối phù hợp với môi trường của bạn:

```python
ODOO_URL = "http://localhost:8070"
ODOO_DB = "sgt_odoo_01"
ODOO_USERNAME = "your_email@example.com"
ODOO_PASSWORD = "your_password"
```

> Lưu ý: Không commit mật khẩu thật hoặc thông tin nhạy cảm lên Git repository.

## 4. Định dạng file `sample_deals.csv`

File CSV sử dụng mã hóa UTF-8 (`utf-8-sig`) và chứa các cột tương ứng với dữ liệu lead/deal, ví dụ:

| deal_id | name | contact_name | phone | email_from | event | event_location |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| DEAL_001 | Goi trien khai ERP - Cong ty ABC | Nguyen Van A | 0901234567 | a.nguyen@abc.vn | Tech Summit 2026 | TP.HCM |
| DEAL_002 | Tu van he thong CRM - Shop XYZ | Tran Thi B | 0912345678 | b.tran@xyz.vn | Retail Expo | TP.HCM |

## 5. Cách chạy script

Dùng `Path(__file__).resolve().parent` trong `create_lead.py` để đường dẫn tới `sample_deals.csv` luôn chính xác dù chạy từ terminal hay từ nút Run/Debug của IDE:

```powershell
cd D:\odoo19_01\task5-crm-lead-api
python create_lead.py
```

### Luồng xử lý chính
1. Xác thực qua `/xmlrpc/2/common` để lấy `uid`.
2. Đọc từng dòng từ `sample_deals.csv`.
3. Tìm bản ghi `crm.lead` có `x_deal_id` trùng với mã deal hiện tại qua `/xmlrpc/2/object` (`search`).
4. Nếu chưa tồn tại: gọi `create` để tạo bản ghi mới. Nếu đã tồn tại: gọi `write` để cập nhật thông tin mới nhất mà không tạo bản ghi trùng.

## 6. Kiểm tra kết quả

* **Trên giao diện Odoo:** Mở `http://localhost:8070` → vào **CRM** → kiểm tra danh sách/pipeline (xóa bớt bộ lọc mặc định như `My Pipeline` nếu cần xem toàn bộ bản ghi).
* **Kiểm tra chống trùng lặp:** Chạy lại `python create_lead.py` thêm một lần nữa và xác nhận số lượng bản ghi không tăng thêm.
* **Kiểm tra custom fields:** Mở chi tiết bản ghi hoặc kiểm tra trong **Settings > Technical > Database Structure > Fields** (lọc theo `crm.lead`) để xác nhận giá trị `x_deal_id`, `x_event`, `x_event_location`.