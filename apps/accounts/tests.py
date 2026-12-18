from django.test import TestCase

from apps.accounts.models import User


class SignupTests(TestCase):
    def test_signup_by_email_creates_user(self):
        r = self.client.post("/accounts/signup/", {"email": "a@example.com", "password1": "Xk9#mPq2vL", "password2": "Xk9#mPq2vL"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(email="a@example.com").exists())

    def test_login_page_loads(self):
        self.assertEqual(self.client.get("/accounts/login/").status_code, 200)


class GoogleButtonTests(TestCase):
    APP = {"google": {"SCOPE": ["profile", "email"], "APP": {"client_id": "id", "secret": "secret"}}}

    def test_button_shows_on_login_and_signup_when_credentials_exist(self):
        from django.test import override_settings

        with override_settings(SOCIALACCOUNT_PROVIDERS=self.APP):
            for path in ("/accounts/login/", "/accounts/signup/"):
                self.assertContains(self.client.get(path), "Continue with Google")

    def test_button_hidden_without_credentials(self):
        from django.test import override_settings

        with override_settings(SOCIALACCOUNT_PROVIDERS={"google": {"SCOPE": ["profile", "email"]}}):
            self.assertNotContains(self.client.get("/accounts/login/"), "Continue with Google")
