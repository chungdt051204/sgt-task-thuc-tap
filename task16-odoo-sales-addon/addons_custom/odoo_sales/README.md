# Sales KPI (Odoo 19)

Theo dõi mục tiêu và thực tế doanh số theo tháng.

## Cài đặt
1. Chép thư mục `sales_kpi` vào một thư mục nằm trong `addons_path`.
2. Restart Odoo, Update Apps List, cài **Sales KPI**.
3. Menu **KPI Sales** > **Tạo KPI từ dữ liệu**, sau đó sửa target theo kế hoạch.

## Quyền
| Người dùng | Quyền |
|---|---|
| User nội bộ | Chỉ xem KPI của mình |
| Settings Admin, Sales Administrator | Xem, sửa KPI của tất cả |

## Cách tính
- `actual_revenue`: đơn đã Confirm, chưa thuế, theo `date_order`.
- `won_deals`: cơ hội thắng theo `date_closed`.
- `conversion_rate`: thắng / (thắng + thua).
- Dự báo: thực tế / số ngày đã qua x số ngày trong tháng.
- Xếp hạng: theo % đạt doanh số trong tháng.
- Phòng kinh doanh: Group By trong list/pivot (cộng target của nhân viên).

## Test case
| Test | Kỳ vọng |
|---|---|
| test_user_sees_only_own | Không đọc được KPI người khác, không sửa được |
| test_manager_sees_all | Thấy mọi KPI |
| test_actuals_and_rank | Báo giá không tính; Confirm và Won cập nhật KPI, hạng |
| test_month_normalized | Tháng luôn lưu là ngày 1 |

    docker compose exec odoo odoo -d sgt_odoo_01 -u sales_kpi --test-enable \
      --test-tags /sales_kpi --stop-after-init --http-port=8099 \
      --db_host=db --db_user=odoo --db_password=odoo
