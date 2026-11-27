from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    rental_order_ids = fields.One2many(
        comodel_name="tool.rental.order",
        inverse_name="partner_id",
        string="Rental Orders",
    )
    rental_order_count = fields.Integer(
        string="Rental Count",
        compute="_compute_rental_order_count",
    )

    @api.depends("rental_order_ids")
    def _compute_rental_order_count(self):
        for partner in self:
            partner.rental_order_count = len(partner.rental_order_ids)

    def action_view_rental_orders(self):
        self.ensure_one()
        return {
            "name": "Rental Orders",
            "type": "ir.actions.act_window",
            "res_model": "tool.rental.order",
            "view_mode": "list,form,kanban",
            "domain": [("partner_id", "=", self.id)],
            "context": {"default_partner_id": self.id},
        }