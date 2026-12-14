from __future__ import annotations

import unittest

from core.models import ProductRecord, ValidationError


class TestValidation(unittest.TestCase):
    def test_product_record_valid(self):
        rec = ProductRecord(
            title="X",
            price=1.23,
            currency="usd",
            availability="In Stock",
            url="https://example.com",
            category="cat",
        )
        self.assertEqual(rec.currency, "USD")

    def test_product_record_invalid_missing_title(self):
        with self.assertRaises(ValidationError):
            ProductRecord(
                title="",
                price=1.23,
                currency="USD",
                availability="In Stock",
                url="https://example.com",
                category="cat",
            )


if __name__ == "__main__":
    unittest.main()