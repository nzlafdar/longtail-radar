import unittest

from longtail_radar.server import DASHBOARD


class DashboardA11y(unittest.TestCase):
    def test_mint_label_and_live_regions(self):
        self.assertIn('<label for="mint">', DASHBOARD)
        self.assertEqual(DASHBOARD.count('aria-live="polite"'), 2)

    def test_buttons_focus_and_landmarks(self):
        self.assertEqual(DASHBOARD.count('type="button"'), 2)
        self.assertIn(":focus-visible", DASHBOARD)
        self.assertIn("<main>", DASHBOARD)
        self.assertIn("<footer>", DASHBOARD)
        self.assertIn('aria-hidden="true"', DASHBOARD)
        self.assertIn("<h2>", DASHBOARD)


if __name__ == "__main__":
    unittest.main()
