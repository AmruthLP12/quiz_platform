from django.test import TestCase

from apps.accounts.models import User


class SignupTests(TestCase):
    def test_signup_by_email_creates_user(self):
        r = self.client.post("/accounts/signup/", {"email": "a@example.com", "password1": "Xk9#mPq2vL", "password2": "Xk9#mPq2vL"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(email="a@example.com").exists())

    def test_login_page_loads(self):
        self.assertEqual(self.client.get("/accounts/login/").status_code, 200)
