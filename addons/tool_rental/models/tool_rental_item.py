from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ToolRentalItem(models.Model):
    _name = "tool.rental.item"
    _description = "Rental Tool"
    _order = "name, id"

    name = fields.Char(string="Name", required=True)
    inventory_number = fields.Char(
        string="Inventory Number",
        required=True,
        copy=False,
    )
    daily_rate = fields.Float(
        string="Daily Rate",
        required=True,
        digits=(16, 2),
        default=0.0,
    )
    is_available = fields.Boolean(
        string="Available",
        compute="_compute_is_available",
        store=True,
    )
    order_line_ids = fields.One2many(
        comodel_name="tool.rental.order.line",
        inverse_name="tool_id",
        string="Rental Lines",
    )
    deposit_amount = fields.Float(
        string="Deposit Amount",
        digits=(16, 2),
        default=0.0,
    )

    _inventory_number_uniq = models.Constraint(
        "UNIQUE(inventory_number)",
        "Inventory number must be unique!",
    )

    @api.depends(
        "order_line_ids.order_id.state",
        "order_line_ids.order_id.issue_date",
        "order_line_ids.order_id.planned_return_date",
        "order_line_ids.tool_id",
    )
    def _compute_is_available(self):
        real_ids = [rec.id for rec in self if isinstance(rec.id, int)]
        busy_tool_ids = set()
        if real_ids:
            active_lines = self.env["tool.rental.order.line"].search([
                ("tool_id", "in", real_ids),
                ("order_id.state", "in", ("rented", "paid")),
            ])
            busy_tool_ids = set(active_lines.mapped("tool_id").ids)

        for item in self:
            real_id = item.id if isinstance(item.id, int) else item._origin.id
            item.is_available = (
                real_id not in busy_tool_ids if isinstance(real_id, int) else True
            )
            
    @api.constrains("daily_rate")
    def _check_daily_rate(self):
        for item in self:
            if item.daily_rate < 0:
                raise ValidationError(_("Daily rate cannot be negative."))
            
    @api.constrains("daily_rate", "deposit_amount")
    def _check_amounts(self):
        for item in self:
            if item.daily_rate < 0:
                raise ValidationError(_("Daily rate cannot be negative."))
            if item.deposit_amount < 0:
                raise ValidationError(_("Deposit amount cannot be negative."))