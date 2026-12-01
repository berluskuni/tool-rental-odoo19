import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE tool_rental_order_line AS line
           SET daily_rate = item.daily_rate
          FROM tool_rental_item AS item
         WHERE line.tool_id = item.id
           AND (line.daily_rate IS NULL OR line.daily_rate = 0)
        """
    )
    _logger.info(
        "tool_rental 19.0.1.0.1: backfilled daily_rate on %s existing order line(s).",
        cr.rowcount,
    )