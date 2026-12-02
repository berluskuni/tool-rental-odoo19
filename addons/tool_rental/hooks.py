import logging
from odoo import SUPERUSER_ID, api, fields

_logger = logging.getLogger(__name__)


def _get_or_create_demo_tool(env, code="DEMO-INV-001", name="Demo Rental Tool", target_rate=500.0):
    Tool = env["tool.rental.item"].sudo()
    tool = Tool.search([("inventory_number", "=", code)], limit=1)
    if not tool:
        vals = {
            "name": name,
            "inventory_number": code,
        }
        if "daily_rate" in Tool._fields:
            vals["daily_rate"] = target_rate
        # Populate any other required fields on tool.rental.item if present.
        for field_name, field in Tool._fields.items():
            if field_name in vals or not field.required or field.readonly:
                continue
            if field.type == "char":
                vals[field_name] = f"{code}-{field_name.upper()}"
            elif field.type in ("integer", "float", "monetary"):
                vals[field_name] = target_rate if "rate" in field_name or "price" in field_name else 1
            elif field.type == "boolean":
                vals[field_name] = False
            elif field.type == "date":
                vals[field_name] = fields.Date.context_today(Tool)
            elif field.type == "datetime":
                vals[field_name] = fields.Datetime.now()
            elif field.type == "selection" and field.selection:
                sel = field.selection(Tool) if callable(field.selection) else field.selection
                if sel:
                    vals[field_name] = sel[0][0]
            elif field.type == "many2one":
                rel = env[field.comodel_name].sudo().search([], limit=1)
                if rel:
                    vals[field_name] = rel.id

        tool = Tool.create(vals)
        _logger.info("Created demo rental tool (id=%s, inventory_number=%s).", tool.id, tool.inventory_number)
    return tool


def _ensure_demo_order(env, order_ref, target_amount, currency_uah, tool):
    Order = env["tool.rental.order"].sudo()
    Line = env["tool.rental.order.line"].sudo()
    existing = Order.search([("name", "=", order_ref)], order="id asc")

    if len(existing) > 1:
        _logger.warning(
            "Found %s duplicate records for %s; removing extras.",
            len(existing) - 1,
            order_ref,
        )
        existing[1:].unlink()

    order = existing[:1]

    if order:
        # Reset order to draft so order lines can be rebuilt cleanly for demo verification.
        order.write({
            "state": "draft",
            "payment_reference": False,
            "actual_return_date": False,
            "is_overdue": False,
            "currency_id": currency_uah.id,
        })
        order.line_ids.unlink()
    else:
        partner = env["res.partner"].sudo().search([], limit=1)
        if not partner:
            partner = env["res.partner"].sudo().create({"name": "Demo Rental Customer"})

        today = fields.Date.context_today(order)
        planned_return = fields.Date.add(today, days=7)

        order = Order.create({
            "name": order_ref,
            "partner_id": partner.id,
            "currency_id": currency_uah.id,
            "issue_date": today,
            "planned_return_date": planned_return,
            "state": "draft",
        })
        _logger.info("Created demo rental order %s (id=%s).", order_ref, order.id)

    # Create a single line whose subtotal equals target_amount (1 day * target_amount).
    Line.create({
        "order_id": order.id,
        "tool_id": tool.id,
        "daily_rate": target_amount,
        "days": 1,
        "is_penalty": False,
    })

    # Issue the order so it enters 'rented' state and passes webhook state checks.
    if order.state == "draft":
        order.action_issue()

    return order


def post_init_hook(env):
    if not isinstance(env, api.Environment):
        env = api.Environment(env, SUPERUSER_ID, {})

    currency_uah = (
        env["res.currency"]
        .with_context(active_test=False)
        .sudo()
        .search([("name", "=", "UAH")], limit=1)
    )
    if currency_uah and not currency_uah.active:
        currency_uah.write({"active": True})

    tool_001 = _get_or_create_demo_tool(
        env, code="DEMO-INV-001", name="Demo Rental Tool 001", target_rate=500.0
    )
    tool_002 = _get_or_create_demo_tool(
        env, code="DEMO-INV-002", name="Demo Rental Tool 002", target_rate=500.0
    )

    # Primary order for 200 OK payment/idempotency checks and 401 signature checks.
    _ensure_demo_order(env, "RENT/2026/0001", 500.00, currency_uah, tool_001)
    # Secondary order for 409 conflict testing when reusing tx_demo_001.
    _ensure_demo_order(env, "RENT/2026/0002", 500.00, currency_uah, tool_002)