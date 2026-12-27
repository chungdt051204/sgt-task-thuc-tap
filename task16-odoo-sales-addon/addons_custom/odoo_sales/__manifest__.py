{
    "name": "Sales KPI",
    "version": "19.0.1.0.0",
    "summary": "KPI doanh số theo tháng cho nhân viên và phòng kinh doanh",
    "category": "Sales",
    "depends": ["sale", "crm"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "views/sales_kpi_views.xml",
        "data/cron.xml",
    ],
    "demo": ["demo/demo.xml"],
    "application": True,
    "license": "LGPL-3",
}
