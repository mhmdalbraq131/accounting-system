from decimal import Decimal

import pytest

from app.accounting.payment_journal import payment_journal_lines


@pytest.mark.parametrize(
    ("payment_type", "source_id", "destination_id"),
    [
        ("receipt", 10, 20),  # receivable -> cash/bank
        ("payment", 20, 30),  # cash/bank -> payable
        ("transfer", 20, 21),
    ],
)
def test_payment_journal_debits_destination_and_credits_source(
    payment_type: str, source_id: int, destination_id: int
) -> None:
    lines = payment_journal_lines(
        payment_type, source_id, destination_id, Decimal("125.50")
    )

    assert lines == [
        {"account_id": destination_id, "debit": Decimal("125.50"), "credit": Decimal("0")},
        {"account_id": source_id, "debit": Decimal("0"), "credit": Decimal("125.50")},
    ]


def test_payment_reversal_is_exact_opposite_of_original() -> None:
    original = payment_journal_lines("receipt", 10, 20, Decimal("80"))
    reversal = payment_journal_lines("receipt", 10, 20, Decimal("80"), reversal=True)

    original_by_account = {
        line["account_id"]: (line["debit"], line["credit"]) for line in original
    }
    reversal_by_account = {
        line["account_id"]: (line["debit"], line["credit"]) for line in reversal
    }

    assert reversal_by_account == {
        account_id: (credit, debit)
        for account_id, (debit, credit) in original_by_account.items()
    }


@pytest.mark.parametrize(
    ("payment_type", "source_id", "destination_id", "amount"),
    [
        ("unknown", 1, 2, Decimal("1")),
        ("receipt", 1, 1, Decimal("1")),
        ("receipt", 1, 2, Decimal("0")),
    ],
)
def test_payment_journal_rejects_invalid_input(
    payment_type: str, source_id: int, destination_id: int, amount: Decimal
) -> None:
    with pytest.raises(ValueError):
        payment_journal_lines(payment_type, source_id, destination_id, amount)
