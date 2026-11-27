from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestToolRental(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Test Customer"})
        cls.tool_drill = cls.env["tool.rental.item"].create({
            "name": "Bosch Hammer Drill",
            "inventory_number": "INV-TEST-001",
            "daily_rate": 200.0,
        })
        cls.tool_saw = cls.env["tool.rental.item"].create({
            "name": "Makita Circular Saw",
            "inventory_number": "INV-TEST-002",
            "daily_rate": 300.0,
        })

        user_group = cls.env.ref("tool_rental.group_tool_rental_user")
        cls.user_a = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Rental User A",
            "login": "rental_user_a",
            "email": "user_a@example.com",
            "group_ids": [(6, 0, [user_group.id])],
        })
        cls.user_b = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Rental User B",
            "login": "rental_user_b",
            "email": "user_b@example.com",
            "group_ids": [(6, 0, [user_group.id])],
        })

    def test_01_order_lifecycle_and_availability(self):
        today = fields.Date.context_today(self)
        order1 = self.env["tool.rental.order"].create({
            "partner_id": self.partner.id,
            "issue_date": today,
            "planned_return_date": today + timedelta(days=3),
            "line_ids": [(0, 0, {"tool_id": self.tool_drill.id, "days": 3})],
        })
        self.assertTrue(order1.name.startswith("RENT/"))
        self.assertEqual(order1.amount_total, 600.0)
        self.assertTrue(self.tool_drill.is_available)

        order1.action_issue()
        self.assertEqual(order1.state, "rented")
        self.assertFalse(self.tool_drill.is_available)

        # Second active order with the same tool must fail
        with self.assertRaises(ValidationError):
            order2 = self.env["tool.rental.order"].create({
                "partner_id": self.partner.id,
                "issue_date": today,
                "planned_return_date": today + timedelta(days=2),
                "line_ids": [(0, 0, {"tool_id": self.tool_drill.id, "days": 2})],
            })
            order2.action_issue()

        # On-time return releases the tool
        order1.action_return()
        self.assertEqual(order1.state, "returned")
        self.assertTrue(self.tool_drill.is_available)

    def test_02_late_return_wizard_adds_penalty(self):
        today = fields.Date.context_today(self)
        issue_date = today - timedelta(days=5)
        planned_return = today - timedelta(days=2)  # 2 days overdue

        order = self.env["tool.rental.order"].create({
            "partner_id": self.partner.id,
            "issue_date": issue_date,
            "planned_return_date": planned_return,
            "line_ids": [(0, 0, {"tool_id": self.tool_saw.id, "days": 3})],
        })
        order.action_issue()

        action = order.action_return()
        self.assertIsInstance(action, dict)
        self.assertEqual(action.get("res_model"), "tool.rental.late.return.wizard")

        wizard = self.env["tool.rental.late.return.wizard"].with_context(
            **action["context"]
        ).create({})
        self.assertEqual(wizard.overdue_days, 2)
        wizard.action_confirm_return()

        self.assertEqual(order.state, "returned")
        penalty_lines = order.line_ids.filtered(lambda l: l.is_penalty)
        self.assertEqual(len(penalty_lines), 1)
        # 300 * 2 * 1.5 = 900; base = 300 * 3 = 900; total = 1800
        self.assertEqual(penalty_lines.subtotal, 900.0)
        self.assertEqual(order.amount_total, 1800.0)

    def test_03_cron_marks_overdue_and_creates_activity(self):
        today = fields.Date.context_today(self)
        order = self.env["tool.rental.order"].create({
            "partner_id": self.partner.id,
            "user_id": self.user_a.id,
            "issue_date": today - timedelta(days=4),
            "planned_return_date": today - timedelta(days=1),
            "line_ids": [(0, 0, {"tool_id": self.tool_drill.id, "days": 3})],
        })
        order.action_issue()
        self.assertFalse(order.is_overdue)

        self.env["tool.rental.order"]._cron_check_overdue_orders()
        self.assertTrue(order.is_overdue)
        self.assertTrue(order.activity_ids)

    def test_04_security_acl_and_record_rules(self):
        # Regular user cannot create tools
        with self.assertRaises(AccessError):
            self.env["tool.rental.item"].with_user(self.user_a).create({
                "name": "Unauthorized Tool",
                "inventory_number": "INV-UNAUTH",
                "daily_rate": 100.0,
            })

        today = fields.Date.context_today(self)
        order_a = self.env["tool.rental.order"].with_user(self.user_a).create({
            "partner_id": self.partner.id,
            "user_id": self.user_a.id,
            "issue_date": today,
            "planned_return_date": today + timedelta(days=1),
            "line_ids": [(0, 0, {"tool_id": self.tool_drill.id, "days": 1})],
        })

        # User B must not see User A's order
        visible_for_b = self.env["tool.rental.order"].with_user(self.user_b).search([
            ("id", "=", order_a.id),
        ])
        self.assertFalse(visible_for_b)
        
        # User A cannot cancel or unlink own order
        with self.assertRaises(AccessError):
            order_a.with_user(self.user_a).action_cancel()
        with self.assertRaises(AccessError):
            order_a.with_user(self.user_a).unlink()