{
    "name": "Tool Rental",
    "version": "19.0.1.0.0",
    "category": "Operations",
    "summary": "Tool rental management: issue, return, payment webhook",
    "author": "Serhii Hanzhela",
    "license": "LGPL-3",
    "depends": [
        "base",
        "contacts",
        "mail",
    ],
    "data": [
        "data/ir_sequence_data.xml",
        "data/ir_cron_data.xml",
        ],
    "installable": True,
    "application": True,
}