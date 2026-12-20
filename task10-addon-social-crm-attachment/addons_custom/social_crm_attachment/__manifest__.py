{
    "name": "CRM Deal Attachment API",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Upload base64 screenshot images as ir.attachment linked to CRM deals",
    "description": """
        Provides a REST API endpoint to receive base64-encoded images from external
        applications, validate MIME type, size, and target CRM deal, and attach
        the image to crm.lead via ir.attachment.
    """,
    "author": "Do Thanh Chung",
    "license": "LGPL-3",
    "depends": [
        "base",
        "crm",
    ],
    "data": [],
    "installable": True,
    "application": False,
    "auto_install": False,
}