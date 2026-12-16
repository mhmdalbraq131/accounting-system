from decimal import Decimal
from typing import Any


def payment_journal_lines(
    payment_type: str,
    source_account_id: int,
    destination_account_id: int,
    amount: Decimal,
    *,
    reversal: bool = False,
) -> list[dict[str, Any]]:
    """Build balanced journal lines for a payment or its exact reversal.

    For receipts, source is the receivable account and destination is cash/bank.
    For payments, source is cash/bank and destination is the payable account.
    Transfers follow the same source-to-destination convention.
    """
    if payment_type not in {"receipt", "payment", "transfer"}:
        raise ValueError("نوع الدفعة غير مدعوم")
    if source_account_id == destination_account_id:
        raise ValueError("حساب المصدر والوجهة يجب أن يكونا مختلفين")
    value = Decimal(str(amount))
    if value <= 0:
        raise ValueError("مبلغ الدفعة يجب أن يكون أكبر من صفر")

    debit_account_id, credit_account_id = (
        (source_account_id, destination_account_id)
        if reversal
        else (destination_account_id, source_account_id)
    )
    return [
        {"account_id": debit_account_id, "debit": value, "credit": Decimal("0")},
        {"account_id": credit_account_id, "debit": Decimal("0"), "credit": value},
    ]
