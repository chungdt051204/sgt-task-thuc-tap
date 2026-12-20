{
    'name': 'CRM Lead Sync Contact to Odoo 2',
    'version': '19.0.1.0.0',
    'category': 'Sales/CRM',
    'summary': 'Create/update Contact on Odoo 1 from CRM Lead and sync to Odoo 2 via XML-RPC',
    'depends': ['crm'],
    'data': [
        'views/crm_lead_views.xml',
    ],
    'installable': True,
    'application': False,
}