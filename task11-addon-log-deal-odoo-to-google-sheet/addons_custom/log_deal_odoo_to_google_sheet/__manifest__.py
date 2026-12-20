{
    "name": "CRM Deal Google Sheet Log",
    "version": "19.0.1.0.0",
    "category": "CRM",
    "summary": "Log CRM deals created via wizard to Google Sheets with async retry queue",
    "description": """
        Logs CRM deals/leads created through a wizard into a Google Sheet for monitoring.
        Isolates Google Sheets errors so deal creation is never rolled back, and queues
        failed syncs for automatic retry.
    """,
    "author": "Saigon Trade",
    "license": "LGPL-3",
    "depends": [
        "base",
        "crm",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_cron_data.xml",
        "views/deal_sheet_log_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}