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

        # Wrong amount -> 422
        res_422 = self._post_webhook(
            {
                "order_ref": self.order.name,
                "amount": 499.0,
                "currency": "UAH",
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
            "currency": "UAH",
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