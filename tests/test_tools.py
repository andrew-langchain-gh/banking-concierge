import unittest

from concierge.tools import transfer_funds


def _transfer(from_account: str, to_account: str, amount: float) -> dict:
    return transfer_funds.invoke(
        {"from_account": from_account, "to_account": to_account, "amount": amount}
    )


class TransferFundsTest(unittest.TestCase):
    def test_same_owner_transfer_with_sufficient_funds_is_submitted(self):
        result = _transfer("1234", "5678", 600)
        self.assertEqual(result["status"], "submitted")
        self.assertTrue(result["confirmation"].startswith("MNB-XFER-"))

    def test_rejects_invalid_transfers(self):
        cases = {
            "unknown source": ("0000", "5678", 100, "Unknown account: 0000"),
            "unknown destination": ("1234", "0000", 100, "Unknown account: 0000"),
            "different owners": ("1234", "2233", 100, "Accounts belong to different customers"),
            "insufficient funds": ("5678", "1234", 5000, "Insufficient funds"),
            "same account": ("1234", "1234", 100, "must be different"),
            "zero amount": ("1234", "5678", 0, "amount must be positive"),
            "negative amount": ("1234", "5678", -50, "amount must be positive"),
        }
        for name, (from_account, to_account, amount, message) in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, message):
                    _transfer(from_account, to_account, amount)


if __name__ == "__main__":
    unittest.main()
