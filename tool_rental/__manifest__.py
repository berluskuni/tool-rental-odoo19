{
    "name": "Tool Rental",
    "version": "19.0.1.1.0",
    "category": "Operations",
    "summary": "Tool rental management with anti-overbooking calendar, deposits, late penalties, analytics, and PDF contracts",
    "author": "Serhii Hanzhela",
    "website": "https://github.com/berluskuni/tool-rental-odoo19",
    "license": "LGPL-3",
    "depends": [
        "base",
        "contacts",
        "mail",
    ],
    "data": [
        "security/tool_rental_security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "data/ir_cron_data.xml",
        "views/tool_rental_item_views.xml",
        "views/tool_rental_order_views.xml",
        "views/tool_rental_late_return_wizard_views.xml",
        "views/res_partner_views.xml",
        "views/tool_rental_menus.xml",
        "report/tool_rental_order_report.xml"
        ],
    "demo": [
        "demo/tool_rental_demo.xml",
    ],
    "images": [
        "static/description/banner.png",
    ],
    "installable": True,
    "application": True,
}