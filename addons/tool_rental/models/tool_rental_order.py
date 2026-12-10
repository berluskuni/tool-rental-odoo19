from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError, AccessError


class ToolRentalOrder(models.Model):
    _name = "tool.rental.order"
    _description = "Tool Rental Order"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"
    _payment_reference_unique = models.Constraint(
        "UNIQUE(payment_reference)",
        "Payment transaction reference must be unique across rental orders.",
    )

    name = fields.Char(
        string="Order Reference",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _("New"),
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Customer",
        required=True,
        tracking=True,
    )
    user_id = fields.Many2one(
        comodel_name="res.users",
        string="Responsible",
        default=lambda self: self.env.user,
        required=True,
        tracking=True,
    )
    issue_date = fields.Date(
        string="Issue Date",
        default=fields.Date.context_today,
        required=True,
        tracking=True,
    )
    planned_return_date = fields.Date(
        string="Planned Return Date",
        required=True,
        tracking=True,
    )
    actual_return_date = fields.Date(
        string="Actual Return Date",
        readonly=True,
        tracking=True,
    )
    is_overdue = fields.Boolean(
        string="Overdue",
        default=False,
        copy=False,
        tracking=True,
    )
    payment_reference = fields.Char(
        string="Payment Reference",
        readonly=True,
        copy=False,
        tracking=True,
    )
    line_ids = fields.One2many(
        comodel_name="tool.rental.order.line",
        inverse_name="order_id",
        string="Order Lines",
    )
    amount_total = fields.Float(
        string="Total Amount",
        compute="_compute_amount_total",
        store=True,
        digits=(16, 2),
        tracking=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("rented", "Rented"),
            ("paid", "Paid"),
            ("returned", "Returned"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        default="draft",
        required=True,
        tracking=True,
    )
    deposit_amount = fields.Float(
        string="Deposit Amount",
        digits=(16, 2),
        default=0.0,
        tracking=True,
    )
    deposit_retained_amount = fields.Float(
        string="Retained Deposit",
        digits=(16, 2),
        default=0.0,
        readonly=True,
        copy=False,
        tracking=True,
    )
    deposit_refunded_amount = fields.Float(
        string="Refunded Deposit",
        compute="_compute_deposit_refunded_amount",
        store=True,
        digits=(16, 2),
    )
    deposit_state = fields.Selection(
        selection=[
            ("none", "No Deposit"),
            ("held", "Held"),
            ("returned", "Returned"),
            ("partially_retained", "Partially Retained"),
            ("retained", "Retained"),
        ],
        string="Deposit Status",
        default="none",
        copy=False,
        tracking=True,
    )

    @api.depends("line_ids.subtotal")
    def _compute_amount_total(self):
        for order in self:
            order.amount_total = sum(order.line_ids.mapped("subtotal"))

    @api.constrains("issue_date", "planned_return_date")
    def _check_dates(self):
        for order in self:
            if (
                order.issue_date
                and order.planned_return_date
                and order.planned_return_date < order.issue_date
            ):
                raise ValidationError(
                    _("Planned return date cannot be earlier than the issue date.")
                )

    @api.constrains("state", "line_ids", "issue_date", "planned_return_date")
    def _check_tools_availability(self):
        for order in self:
            if order.state not in ("rented", "paid"):
                continue
            if not order.issue_date or not order.planned_return_date:
                continue

            regular_lines = order.line_ids.filtered(lambda l: not l.is_penalty and l.tool_id)
            tool_ids = regular_lines.mapped("tool_id").ids
            if not tool_ids:
                continue

            if len(tool_ids) != len(set(tool_ids)):
                raise ValidationError(
                    _("The same tool cannot appear multiple times in one active order.")
                )

            domain = [
                ("order_id.state", "in", ("rented", "paid")),
                ("tool_id", "in", tool_ids),
                ("order_id.issue_date", "<=", order.planned_return_date),
                ("order_id.planned_return_date", ">=", order.issue_date),
            ]
            if isinstance(order.id, int):
                domain.append(("order_id", "!=", order.id))

            conflicting_lines = self.env["tool.rental.order.line"].search(domain)
            if conflicting_lines:
                tools_str = ", ".join(
                    sorted(set(conflicting_lines.mapped("tool_id.display_name")))
                )
                raise ValidationError(
                    _(
                        "The following tool(s) are already booked for overlapping dates (%s - %s): %s"
                    )
                    % (order.issue_date, order.planned_return_date, tools_str)
                    
                )
                
    @api.depends("deposit_amount", "deposit_retained_amount")
    def _compute_deposit_refunded_amount(self):
        for order in self:
            refunded = (order.deposit_amount or 0.0) - (order.deposit_retained_amount or 0.0)
            order.deposit_refunded_amount = max(refunded, 0.0)

    @api.onchange("line_ids")
    def _onchange_line_ids_deposit(self):
        for order in self:
            if order.state == "draft":
                regular_lines = order.line_ids.filtered(lambda l: not l.is_penalty and l.tool_id)
                order.deposit_amount = sum(regular_lines.mapped("tool_id.deposit_amount"))

    @api.constrains("deposit_amount", "deposit_retained_amount")
    def _check_deposit_amounts(self):
        for order in self:
            if order.deposit_amount < 0:
                raise ValidationError(_("Deposit amount cannot be negative."))
            if order.deposit_retained_amount < 0:
                raise ValidationError(_("Retained deposit cannot be negative."))
            if order.deposit_retained_amount > order.deposit_amount + 1e-6:
                raise ValidationError(
                    _("Retained deposit cannot exceed the total deposit amount.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", _("New")) == _("New"):
                vals["name"] = (
                    self.env["ir.sequence"].next_by_code("tool.rental.order")
                    or _("New")
                )
        for vals in vals_list:
            if "deposit_amount" not in vals and vals.get("line_ids"):
                tool_ids = [
                    cmd[2]["tool_id"]
                    for cmd in vals["line_ids"]
                    if isinstance(cmd, (list, tuple))
                    and len(cmd) == 3
                    and cmd[0] == 0
                    and isinstance(cmd[2], dict)
                    and cmd[2].get("tool_id")
                ]
                if tool_ids:
                    tools = self.env["tool.rental.item"].browse(tool_ids)
                    vals["deposit_amount"] = sum(tools.mapped("deposit_amount"))
        return super().create(vals_list)

    def action_issue(self):
        for order in self:
            if order.state != "draft":
                raise UserError(_("Only draft orders can be issued."))
            if not order.line_ids:
                raise UserError(_("Cannot issue an order without tool lines."))
            order.state = "rented"
            order.deposit_state = "held" if order.deposit_amount > 0 else "none"

    def action_return(self):
        self.ensure_one()
        if self.state not in ("rented", "paid"):
            raise UserError(_("Only rented or paid orders can be returned."))
        today = fields.Date.context_today(self)
        if self.planned_return_date and today > self.planned_return_date:
            return {
                "name": _("Late Return"),
                "type": "ir.actions.act_window",
                "res_model": "tool.rental.late.return.wizard",
                "view_mode": "form",
                "target": "new",
                "context": {
                    "default_order_id": self.id,
                    "default_actual_return_date": today,
                },
            }
        self.write({
            "actual_return_date": today,
            "state": "returned",
            "is_overdue": False,
            "deposit_retained_amount": 0.0,
            "deposit_state": "returned" if self.deposit_state == "held" else self.deposit_state,
        })
        self.activity_feedback(["mail.mail_activity_data_todo"])
        return True

    def action_cancel(self):
        if not self.env.user.has_group("tool_rental.group_tool_rental_manager"):
            raise AccessError(_("Only Tool Rental Managers can cancel orders."))
        for order in self:
            if order.state not in ("draft", "rented"):
                raise UserError(_("Only draft or rented orders can be cancelled."))
            order.write({
                "state": "cancelled",
                "is_overdue": False,
                "deposit_retained_amount": 0.0,
                "deposit_state": "returned" if order.deposit_state == "held" else order.deposit_state,
            })

    @api.model
    def _cron_check_overdue_orders(self):
        today = fields.Date.context_today(self)
        overdue_orders = self.search([
            ("state", "in", ("rented", "paid")),
            ("planned_return_date", "<", today),
            ("is_overdue", "=", False),
        ])
        todo_type = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        for order in overdue_orders:
            order.is_overdue = True
            if todo_type and order.user_id:
                order.activity_schedule(
                    activity_type_id=todo_type.id,
                    summary=_("Overdue rental order %s") % order.name,
                    note=_(
                        "Order %s for customer %s is overdue (planned return: %s)."
                    ) % (order.name, order.partner_id.display_name, order.planned_return_date),
                    user_id=order.user_id.id,
                    date_deadline=today,
                )
                


class ToolRentalOrderLine(models.Model):
    _name = "tool.rental.order.line"
    _description = "Tool Rental Order Line"

    order_id = fields.Many2one(
        comodel_name="tool.rental.order",
        string="Rental Order",
        required=True,
        ondelete="cascade",
    )
    tool_id = fields.Many2one(
        comodel_name="tool.rental.item",
        string="Tool",
        required=True,
    )
    daily_rate = fields.Float(
        string="Daily Rate",
        required=True,
        digits=(16, 2),
        default=0.0,
    )
    days = fields.Integer(
        string="Days",
        required=True,
        default=1,
    )
    is_penalty = fields.Boolean(
        string="Penalty Line",
        default=False,
    )
    subtotal = fields.Float(
        string="Subtotal",
        compute="_compute_subtotal",
        store=True,
        digits=(16, 2),
    )
    
    def _get_penalty_multiplier(self):
        raw_val = self.env["ir.config_parameter"].sudo().get_param(
            "tool_rental.penalty_multiplier", "1.5"
        )
        try:
            multiplier = float(raw_val)
        except (ValueError, TypeError):
            multiplier = 1.5
        return multiplier if multiplier >= 0 else 1.5

    @api.depends("daily_rate", "days", "is_penalty")
    def _compute_subtotal(self):
        penalty_multiplier = self._get_penalty_multiplier()
        for line in self:
            multiplier = penalty_multiplier if line.is_penalty else 1.0
            line.subtotal = (line.daily_rate or 0.0) * line.days * multiplier
    
    @api.onchange("tool_id")
    def _onchange_tool_id(self):
        for line in self:
            if line.tool_id:
                line.daily_rate = line.tool_id.daily_rate

    
    @api.constrains("days")
    def _check_days(self):
        for line in self:
            if line.days <= 0:
                raise ValidationError(_("Rental days must be greater than zero."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get("allow_penalty_line"):
            order_ids = {vals.get("order_id") for vals in vals_list if vals.get("order_id")}
            orders = self.env["tool.rental.order"].browse(list(order_ids))
            if any(order.state != "draft" for order in orders):
                raise UserError(_("Order lines can only be added when the order is in Draft state."))
        for vals in vals_list:
            if "daily_rate" not in vals and vals.get("tool_id"):
                tool = self.env["tool.rental.item"].browse(vals["tool_id"])
                vals["daily_rate"] = tool.daily_rate
        return super().create(vals_list)

    def write(self, vals):
        if any(line.order_id.state != "draft" for line in self):
            raise UserError(_("Order lines cannot be modified after the order is issued."))
        return super().write(vals)

    def unlink(self):
        if any(line.order_id.state != "draft" for line in self):
            raise UserError(_("Order lines cannot be deleted after the order is issued."))
        return super().unlink()