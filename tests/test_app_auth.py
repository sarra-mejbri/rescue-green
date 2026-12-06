import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from auth import ROLE_PAGES, USERS, authenticate  # noqa: E402


class AuthTests(unittest.TestCase):
    def test_good_password_returns_profile_without_hash(self):
        profile = authenticate("samu", "samu190")
        self.assertEqual(profile["role"], "samu")
        self.assertNotIn("hash", profile)

    def test_wrong_password_or_unknown_user_is_refused(self):
        self.assertIsNone(authenticate("samu", "mauvais"))
        self.assertIsNone(authenticate("inconnu", "samu190"))

    def test_passwords_are_not_stored_in_clear(self):
        self.assertNotIn("samu190", str(USERS))

    def test_hospital_account_is_bound_to_its_hospital(self):
        self.assertEqual(authenticate("la.rabta", "hopital2026")["hospital"], "Hôpital La Rabta")
        self.assertEqual(ROLE_PAGES["hopital"], ["Tableau de bord", "Hôpital"])


if __name__ == "__main__":
    unittest.main()
