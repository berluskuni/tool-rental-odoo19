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

    def action_confirm_return(self):
        self.ensure_one()
        order = self.order_id
        if order.state not in ("rented", "paid"):
            raise UserError(_("Only rented or paid orders can be returned."))
        if order.issue_date and self.actual_return_date < order.issue_date:
            raise ValidationError(
                _("Actual return date cannot be earlier than the issue date.")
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

        order.write({
            "actual_return_date": self.actual_return_date,
            "state": "returned",
            "is_overdue": False,
        })
        order.activity_feedback(["mail.mail_activity_data_todo"])
        return {"type": "ir.actions.act_window_close"}