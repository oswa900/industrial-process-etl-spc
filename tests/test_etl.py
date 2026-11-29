import unittest
from src.etl_pipeline import run_etl


class TestMedallionETL(unittest.TestCase):
    def test_etl_quarantine_and_silver_counts(self):
        summary = run_etl()
        self.assertGreater(summary["total_raw"], summary["total_silver"])
        self.assertEqual(summary["total_raw"] - summary["total_silver"], summary["rejected"])
        self.assertFalse(summary["audit"].empty)


if __name__ == "__main__":
    unittest.main()
