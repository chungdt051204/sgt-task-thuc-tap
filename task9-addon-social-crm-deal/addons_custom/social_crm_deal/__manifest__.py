{
    "name": "Social CRM Deal",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Save Facebook/TikTok lead information into CRM Deals via REST API",
    "description": """
        Social CRM Deal Integration:
        - Extends crm.lead with social platform fields (Facebook, TikTok).
        - Displays social information on CRM Opportunity views.
        - Provides REST API endpoint POST /social_deal/create with API Key authentication and CORS support.
    """,
    "author": "Do Thanh Chung",
    "license": "LGPL-3",
    "depends": ["base", "crm"],
    "data": [
        "views/crm_lead_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}