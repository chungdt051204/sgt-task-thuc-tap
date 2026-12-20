{
    "name": "CRM Contact Bulk Deal",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Create CRM deals (opportunities) in bulk from selected contacts using a wizard",
    "description": """
        Allows selecting multiple contacts (res.partner) and opening a wizard
        to create CRM opportunities (crm.lead) with Deal Name, Amount, Notes,
        Event, and Event Location.
    """,
    "author": "Do Thanh Chung",
    "license": "LGPL-3",
    "depends": [
        "base",
        "contacts",
        "crm",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/create_deal_wizard_views.xml",
        "views/res_partner_views.xml",
    ],
    "installable": True,
    "application": False,
}