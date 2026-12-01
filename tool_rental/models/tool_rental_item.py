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

    _inventory_number_uniq = models.Constraint(
        "UNIQUE(inventory_number)",
        "Inventory number must be unique!",
    )

    @api.depends("order_line_ids.order_id.state")
    def _compute_is_available(self):
        active_lines = self.env["tool.rental.order.line"].search([
            ("tool_id", "in", self.ids),
            ("order_id.state", "in", ("rented", "paid")),
        ])
        busy_tool_ids = set(active_lines.mapped("tool_id").ids)
        for item in self:
            item.is_available = item.id not in busy_tool_ids
            
    @api.constrains("daily_rate")
    def _check_daily_rate(self):
        for item in self:
            if item.daily_rate < 0:
                raise ValidationError(_("Daily rate cannot be negative."))