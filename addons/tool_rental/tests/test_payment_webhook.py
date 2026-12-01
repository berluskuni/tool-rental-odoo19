from datetime import timedelta
import hashlib
import hmac
import json
import os
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestPaymentWebhook(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.secret = "test-webhook-secret-xyz"
        env_patcher = patch.dict(os.environ, {"ODOO_WEBHOOK_SECRET": cls.secret})
        env_patcher.start()
        cls.addClassCleanup(env_patcher.stop)
        cls.env["ir.config_parameter"].sudo().set_param(
            "tool_rental.webhook_secret", cls.secret
        )
        cls.partner = cls.env["res.partner"].create({"name": "Webhook Customer"})
        cls.tool = cls.env["tool.rental.item"].create({
            "name": "Webhook Drill",
            "inventory_number": "INV-WH-001",
            "daily_rate": 250.0,
        })
        today = fields.Date.context_today(cls.env["tool.rental.order"])
        cls.order = cls.env["tool.rental.order"].create({
            "partner_id": cls.partner.id,
            "issue_date": today,
            "planned_return_date": today + timedelta(days=2),
            "line_ids": [(0, 0, {"tool_id": cls.tool.id, "days": 2})],
        })

    def _post_webhook(self, payload, secret=None):
        raw_bytes = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if secret is not None:
            sig = hmac.new(
                secret.encode("utf-8"), raw_bytes, hashlib.sha256
            ).hexdigest()
            headers["X-Signature"] = sig
        return self.url_open(
            "/tool_rental/webhook/payment",
            data=raw_bytes,
            headers=headers,
        )

    def test_01_unauthorized_rejected(self):
        payload = {
            "order_ref": self.order.name,
            "amount": 500.0,
            "currency": "UAH",
            "status": "success",
            "transaction_id": "tx_001",
        }
        res_wrong = self._post_webhook(payload, secret="wrong-secret")
        self.assertEqual(res_wrong.status_code, 401)

        res_missing = self._post_webhook(payload, secret=None)
        self.assertEqual(res_missing.status_code, 401)

    def test_02_amount_mismatch_and_success_idempotency(self):
        self.order.action_issue()
        
        order_currency = self.order.currency_id.name

        # Wrong amount -> 422
        res_422 = self._post_webhook(
            {
                "order_ref": self.order.name,
                "amount": 499.0,
                "currency": order_currency,
                "status": "success",
                "transaction_id": "tx_422",
            },
            secret=self.secret,
        )
        self.assertEqual(res_422.status_code, 422)

        # Correct signature and amount -> 200 OK
        valid_payload = {
            "order_ref": self.order.name,
            "amount": 500.0,
            "currency": order_currency,
            "status": "success",
            "transaction_id": "tx_8f3a21",
        }
        res_ok = self._post_webhook(valid_payload, secret=self.secret)
        self.assertEqual(res_ok.status_code, 200)
        body = res_ok.json()
        self.assertEqual(body["state"], "paid")
        self.assertFalse(body["idempotent"])

        self.order.invalidate_recordset()
        self.assertEqual(self.order.state, "paid")
        self.assertEqual(self.order.payment_reference, "tx_8f3a21")

        # Duplicate delivery with same transaction_id -> 200 idempotent
        res_dup = self._post_webhook(valid_payload, secret=self.secret)
        self.assertEqual(res_dup.status_code, 200)
        self.assertTrue(res_dup.json()["idempotent"])
        
        # 4. Return the order (state -> 'returned') and replay the same webhook
        # Must still return 200 OK (idempotent: True) instead of 409 Conflict
        self.order.write({
            "actual_return_date": self.order.planned_return_date,
            "state": "returned",
        })

        res_after_return = self._post_webhook(valid_payload, secret=self.secret)
        self.assertEqual(res_after_return.status_code, 200)
        body_after_return = res_after_return.json()
        self.assertEqual(body_after_return.get("status"), "ok")
        self.assertTrue(body_after_return.get("idempotent"))
        self.assertEqual(body_after_return.get("state"), "returned")
        self.assertEqual(self.order.payment_reference, "tx_8f3a21")

    def test_03_not_found_and_bad_request(self):
        res_404 = self._post_webhook(
            {
                "order_ref": "RENT/2026/9999",
                "amount": 500.0,
                "currency": "UAH",
                "status": "success",
                "transaction_id": "tx_404",
            },
            secret=self.secret,
        )
        self.assertEqual(res_404.status_code, 404)

        res_400 = self._post_webhook(
            {"order_ref": self.order.name},
            secret=self.secret,
        )
        self.assertEqual(res_400.status_code, 400)
        
    def test_04_replay_tx_and_invalid_currency_or_amount(self):
        # Negative / zero / boolean amount -> 400
        for bad_amount in (0, -100.0, True):
            res_bad = self._post_webhook(
                {
                    "order_ref": self.order.name,
                    "amount": bad_amount,
                    "currency": self.order.currency_id.name,
                    "status": "success",
                    "transaction_id": "tx_bad_amt",
                },
                secret=self.secret,
            )
            self.assertEqual(res_bad.status_code, 400)

        # Pay first order with tx_8f3a21 inside this test's transaction
        self.order.action_issue()
        res_first_paid = self._post_webhook(
            {
                "order_ref": self.order.name,
                "amount": 500.0,
                "currency": self.order.currency_id.name,
                "status": "success",
                "transaction_id": "tx_8f3a21",
            },
            secret=self.secret,
        )
        self.assertEqual(res_first_paid.status_code, 200)

        # Create second rented order and test wrong currency & replay transaction_id
        tool_2 = self.env["tool.rental.item"].create({
            "name": "Webhook Grinder",
            "inventory_number": "INV-WH-002",
            "daily_rate": 300.0,
        })
        today = fields.Date.context_today(self.env["tool.rental.order"])
        order_2 = self.env["tool.rental.order"].create({
            "partner_id": self.partner.id,
            "issue_date": today,
            "planned_return_date": today + timedelta(days=1),
            "line_ids": [(0, 0, {"tool_id": tool_2.id, "days": 1})],
        })
        order_2.action_issue()

        # Wrong currency -> 422
        res_curr = self._post_webhook(
            {
                "order_ref": order_2.name,
                "amount": 300.0,
                "currency": "EUR",
                "status": "success",
                "transaction_id": "tx_wrong_curr",
            },
            secret=self.secret,
        )
        self.assertEqual(res_curr.status_code, 422)

        # Replay transaction_id already used on first order -> 409
        res_replay = self._post_webhook(
            {
                "order_ref": order_2.name,
                "amount": 300.0,
                "currency": order_2.currency_id.name,
                "status": "success",
                "transaction_id": "tx_8f3a21",
            },
            secret=self.secret,
        )
        self.assertEqual(res_replay.status_code, 409)