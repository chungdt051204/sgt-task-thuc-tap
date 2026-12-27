{
    "name": "Match Making",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Matchmaking giữa hai Contact/Doanh nghiệp với model mm.lead và smart button",
    "depends": ["base", "contacts", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "data/mm_stage_data.xml",
        "views/mm_lead_views.xml",
        "views/res_partner_views.xml",
    ],
    "installable": True,
    "application": True,
    "license": "LGPL-3",
}