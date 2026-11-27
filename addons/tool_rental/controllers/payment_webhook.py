import hmac
import json
import logging
import os

from odoo import _, http
from odoo.http import Response, request

_logger = logging.getLogger(__name__)


class ToolRentalPaymentWebhookController(http.Controller):
    @staticmethod
    def _json_response(payload, status=200):
        return Response(
            json.dumps(payload),
            status=status,
            content_type="application/json; charset=utf-8",
        )

    def _get_expected_secret(self):
        param_secret = (
            request.env["ir.config_parameter"]
            .sudo()
            .get_param("tool_rental.webhook_secret")
        )
        return param_secret or os.environ.get("WEBHOOK_SECRET", "")

    @http.route(
        "/tool_rental/payment/webhook",
        type="http",
        auth="public",
        methods=["POST"],
        csrf=False,
    )
    def payment_webhook(self, **kwargs):
        provided_secret = request.httprequest.headers.get("X-Webhook-Secret", "")
        expected_secret = self._get_expected_secret()
        if not expected_secret or not hmac.compare_digest(
            provided_secret, expected_secret
        ):
            _logger.warning("Unauthorized webhook call rejected.")
            return self._json_response(
                {"status": "error", "message": "Unauthorized"},
                status=401,
            )

        raw_body = request.httprequest.get_data(as_text=True) or ""
        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError:
            return self._json_response(
                {"status": "error", "message": "Invalid JSON payload"},
                status=400,
            )

        if not isinstance(data, dict):
            return self._json_response(
                {"status": "error", "message": "JSON object expected"},
                status=400,
            )

        order_ref = (data.get("order_ref") or "").strip()
        payment_id = (data.get("payment_id") or "").strip()
        amount = data.get("amount")

        if not order_ref or not payment_id:
            return self._json_response(
                {
                    "status": "error",
                    "message": "Fields 'order_ref' and 'payment_id' are required",
                },
                status=400,
            )

        Order = request.env["tool.rental.order"].sudo()
        order = Order.search([("name", "=", order_ref)], limit=1)
        if not order:
            return self._json_response(
                {"status": "error", "message": f"Order '{order_ref}' not found"},
                status=404,
            )

        if order.state == "paid" and order.payment_reference == payment_id:
            return self._json_response(
                {
                    "status": "ok",
                    "idempotent": True,
                    "order_ref": order.name,
                    "state": order.state,
                },
                status=200,
            )

        if order.state != "rented":
            return self._json_response(
                {
                    "status": "error",
                    "message": f"Order '{order.name}' cannot be paid in state '{order.state}'",
                },
                status=409,
            )

        order.write({
            "state": "paid",
            "payment_reference": payment_id,
        })
        amount_text = f" ({amount})" if amount is not None else ""
        order.message_post(
            body=_(
                "Payment confirmed via webhook. Transaction ID: %(payment_id)s%(amount)s.",
                payment_id=payment_id,
                amount=amount_text,
            )
        )

        return self._json_response(
            {
                "status": "ok",
                "idempotent": False,
                "order_ref": order.name,
                "state": order.state,
            },
            status=200,
        )