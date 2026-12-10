from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class ToolRentalLateReturnWizard(models.TransientModel):
    _name = "tool.rental.late.return.wizard"
    _description = "Late Return Wizard"

    order_id = fields.Many2one(
        comodel_name="tool.rental.order",
        string="Rental Order",
        required=True,
        readonly=True,
    )
    planned_return_date = fields.Date(
        related="order_id.planned_return_date",
        string="Planned Return Date",
        readonly=True,
    )
    actual_return_date = fields.Date(
        string="Actual Return Date",
        required=True,
        default=fields.Date.context_today,
    )
    overdue_days = fields.Integer(
        string="Overdue Days",
        compute="_compute_overdue_days",
    )
    deposit_amount = fields.Float(
        related="order_id.deposit_amount",
        string="Deposit Amount",
        readonly=True,
    )
    deposit_retained_amount = fields.Float(
        string="Retain from Deposit",
        digits=(16, 2),
    )

    @api.depends("planned_return_date", "actual_return_date")
    def _compute_overdue_days(self):
        for wizard in self:
            if (
                wizard.planned_return_date
                and wizard.actual_return_date
                and wizard.actual_return_date > wizard.planned_return_date
            ):
                wizard.overdue_days = (
                    wizard.actual_return_date - wizard.planned_return_date
                ).days
            else:
                wizard.overdue_days = 0

    @api.onchange("order_id", "actual_return_date")
    def _onchange_deposit_retained(self):
        for wizard in self:
            order = wizard.order_id
            if not order or (order.deposit_amount or 0.0) <= 0:
                wizard.deposit_retained_amount = 0.0
                continue
            multiplier = order.line_ids._get_penalty_multiplier() if order.line_ids else 1.5
            regular_lines = order.line_ids.filtered(lambda l: not l.is_penalty)
            estimated_penalty = sum(
                (line.daily_rate or 0.0) * wizard.overdue_days * multiplier
                for line in regular_lines
            )
            wizard.deposit_retained_amount = min(estimated_penalty, order.deposit_amount)

    def action_confirm_return(self):
        self.ensure_one()
        order = self.order_id
        if order.state not in ("rented", "paid"):
            raise UserError(_("Only rented or paid orders can be returned."))
        if order.issue_date and self.actual_return_date < order.issue_date:
            raise ValidationError(
                _("Actual return date cannot be earlier than the issue date.")
            )
        retained = self.deposit_retained_amount or 0.0
        deposit = order.deposit_amount or 0.0
        if retained < 0:
            raise ValidationError(_("Retained deposit cannot be negative."))
        if retained > deposit + 1e-6:
            raise ValidationError(
                _("Retained deposit cannot exceed the total deposit amount.")
            )

        if self.overdue_days > 0:
            regular_lines = order.line_ids.filtered(lambda l: not l.is_penalty)
            penalty_vals = [
                (
                    0,
                    0,
                    {
                        "tool_id": line.tool_id.id,
                        "days": self.overdue_days,
                        "is_penalty": True,
                        "daily_rate": line.daily_rate,
                    },
                )
                for line in regular_lines
            ]
            if penalty_vals:
                order.with_context(allow_penalty_line=True).write({"line_ids": penalty_vals})

        if deposit <= 0:
            new_deposit_state = "none"
        elif retained <= 1e-6:
            new_deposit_state = "returned"
            retained = 0.0
        elif retained < deposit - 1e-6:
            new_deposit_state = "partially_retained"
        else:
            new_deposit_state = "retained"
            retained = deposit

        order.write({
            "actual_return_date": self.actual_return_date,
            "state": "returned",
            "is_overdue": False,
            "deposit_retained_amount": retained,
            "deposit_state": new_deposit_state,
        })
        order.activity_feedback(["mail.mail_activity_data_todo"])
        return {"type": "ir.actions.act_window_close"}