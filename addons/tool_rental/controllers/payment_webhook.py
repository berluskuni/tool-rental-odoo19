from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os

from odoo import _, http
from odoo.http import Response, request
from odoo.tools.float_utils import float_compare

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
        env_secret = os.environ.get("ODOO_WEBHOOK_SECRET", "").strip()
        if env_secret:
            return env_secret
        # sudo() is required because the webhook endpoint is called by an external
        # payment gateway with auth="public" (public user has no read ACL on ir.config_parameter).
        param_secret = (
            request.env["ir.config_parameter"]
            .sudo()
            .get_param("tool_rental.webhook_secret")
        )
        return param_secret or os.environ.get("WEBHOOK_SECRET", "")

    @staticmethod
    def _log_request(transaction_id, result_label):
        timestamp = datetime.now(timezone.utc).isoformat()
        _logger.info(
            "Payment webhook | time=%s | transaction_id=%s | result=%s",
            timestamp,
            transaction_id or "N/A",
            result_label,
        )

    @http.route(
        "/tool_rental/webhook/payment",
        type="http",
        auth="public",
        methods=["POST"],
        csrf=False,
    )
    def payment_webhook(self, **kwargs):
        raw_bytes = request.httprequest.get_data() or b""
        provided_signature = (
            request.httprequest.headers.get("X-Signature") or ""
        ).strip().lower()

        expected_secret = self._get_expected_secret()
        expected_signature = hmac.new(
            expected_secret.encode("utf-8"),
            raw_bytes,
            hashlib.sha256,
        ).hexdigest().lower()

        if (
            not expected_secret
            or not provided_signature
            or not hmac.compare_digest(provided_signature, expected_signature)
        ):
            self._log_request(None, "401_unauthorized")
            return self._json_response(
                {"status": "error", "message": "Invalid or missing signature"},
                status=401,
            )

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._log_request(None, "400_invalid_json")
            return self._json_response(
                {"status": "error", "message": "Invalid JSON payload"},
                status=400,
            )

        if not isinstance(data, dict):
            self._log_request(None, "400_invalid_payload_type")
            return self._json_response(
                {"status": "error", "message": "JSON object expected"},
                status=400,
            )

        order_ref = (data.get("order_ref") or "").strip()
        transaction_id = (data.get("transaction_id") or "").strip()
        payment_status = (data.get("status") or "").strip().lower()
        currency = (data.get("currency") or "UAH").strip()
        raw_amount = data.get("amount")

        if not order_ref or not transaction_id or raw_amount is None:
            self._log_request(transaction_id, "400_missing_fields")
            return self._json_response(
                {
                    "status": "error",
                    "message": "Fields 'order_ref', 'amount', and 'transaction_id' are required",
                },
                status=400,
            )

        try:
            amount = float(raw_amount)
        except (TypeError, ValueError):
            self._log_request(transaction_id, "400_invalid_amount")
            return self._json_response(
                {"status": "error", "message": "Field 'amount' must be numeric"},
                status=400,
            )

        # sudo() is justified here because external payment notifications arrive under
        # the unauthenticated public user (auth="public"), which has no ACL/record-rule
        # permissions to search or update tool.rental.order records and post chatter messages.
        Order = request.env["tool.rental.order"].sudo()
        order = Order.search([("name", "=", order_ref)], limit=1)
        if not order:
            self._log_request(transaction_id, "404_order_not_found")
            return self._json_response(
                {"status": "error", "message": f"Order '{order_ref}' not found"},
                status=404,
            )

        # Idempotency check: duplicate delivery with the same transaction_id returns 200
        if order.state == "paid" and order.payment_reference == transaction_id:
            self._log_request(transaction_id, "200_idempotent")
            return self._json_response(
                {
                    "status": "ok",
                    "idempotent": True,
                    "order_ref": order.name,
                    "state": order.state,
                },
                status=200,
            )

        if float_compare(amount, order.amount_total, precision_digits=2) != 0:
            self._log_request(transaction_id, "422_amount_mismatch")
            return self._json_response(
                {
                    "status": "error",
                    "message": (
                        f"Amount mismatch: expected {order.amount_total:.2f}, got {amount:.2f}"
                    ),
                },
                status=422,
            )

        if payment_status and payment_status != "success":
            self._log_request(transaction_id, f"400_unsupported_status_{payment_status}")
            return self._json_response(
                {
                    "status": "error",
                    "message": f"Unsupported payment status '{payment_status}'",
                },
                status=400,
            )

        if order.state != "rented":
            self._log_request(transaction_id, f"409_invalid_state_{order.state}")
            return self._json_response(
                {
                    "status": "error",
                    "message": f"Order '{order.name}' cannot be paid in state '{order.state}'",
                },
                status=409,
            )

        order.write({
            "state": "paid",
            "payment_reference": transaction_id,
        })
        order.message_post(
            body=_(
                "Payment confirmed via webhook. Transaction ID: %(tx)s, Amount: %(amount).2f %(currency)s.",
                tx=transaction_id,
                amount=amount,
                currency=currency,
            )
        )
        self._log_request(transaction_id, "200_paid")

        return self._json_response(
            {
                "status": "ok",
                "idempotent": False,
                "order_ref": order.name,
                "state": order.state,
            },
            status=200,
        )