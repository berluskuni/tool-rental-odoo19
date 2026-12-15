# Tool Rental (`tool_rental`)

Equipment and tool rental management module for **Odoo 19.0 Community Edition**, licensed under **LGPL-3**.

## Key Features

- **Rental Order Lifecycle:** Manage orders across `Draft`, `Rented`, `Paid`, and `Returned` stages with sequence numbering and Chatter audit tracking.
- **Anti-Overbooking & Calendar View:** Prevents overlapping rental periods for the same tool, blocks duplicate tool lines within an order, and provides a calendar view for scheduling.
- **Return & Overdue Tracking:** One-click return action records the actual return date, tracks overdue state via a scheduled action (cron), and supports penalty lines.
- **Payment Webhook:** Built-in JSON endpoint for confirming payments by transaction reference.
- **Reporting & PDF Documents:** Switch between list, calendar, pivot, and graph views (including `Total Amount` and `Count`) and print QWeb PDF rental agreements / handover acts.
- **Translations:** Includes English base strings along with Ukrainian (`i18n/uk.po`) and Russian (`i18n/ru.po`) translations.

## Security & Access Rights

- **Tool Rental: User** — create and manage rental orders, issue tools, and process returns.
- **Tool Rental: Manager** — full access to tool catalog setup, order cancellation, and reporting.

## Installation

1. Place `tool_rental` into your Odoo 19 add-ons path and restart the Odoo service.
2. Update the apps list and install **Tool Rental** (optionally with demo data enabled).
3. Ensure `base`, `contacts`, and `mail` are available in your add-ons path.

## License

This module is licensed under the **LGPL-3** license.