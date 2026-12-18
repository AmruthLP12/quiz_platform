from django.test import TestCase

from apps.accounts.models import User


class SignupTests(TestCase):
    def test_signup_by_email_creates_user(self):
        r = self.client.post("/accounts/signup/", {"email": "a@example.com", "password1": "Xk9#mPq2vL", "password2": "Xk9#mPq2vL", "first_name": "Asha"})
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


class NamesAndProfileTests(TestCase):
    def signup(self, **extra):
        data = {"email": "new@example.com", "password1": "S0me-long-pass!", "password2": "S0me-long-pass!", **extra}
        return self.client.post("/accounts/signup/", data)

    def test_signup_page_asks_for_names(self):
        r = self.client.get("/accounts/signup/")
        self.assertContains(r, 'name="first_name"')
        self.assertContains(r, 'name="last_name"')

    def test_signup_saves_names(self):
        self.signup(first_name=" Asha ", last_name="Rao")
        u = User.objects.get(email="new@example.com")
        self.assertEqual((u.first_name, u.last_name), ("Asha", "Rao"))

    def test_last_name_is_optional_but_first_name_is_not(self):
        self.signup(first_name="Asha", last_name="")
        self.assertTrue(User.objects.filter(email="new@example.com").exists())
        self.client.logout()
        r = self.client.post("/accounts/signup/", {"email": "b@example.com", "password1": "S0me-long-pass!", "password2": "S0me-long-pass!", "first_name": ""})
        self.assertFalse(User.objects.filter(email="b@example.com").exists())
        self.assertContains(r, "This field is required")

    def test_display_name_and_initials(self):
        u = User(email="ravi.k@example.com", first_name="Asha", last_name="Rao")
        self.assertEqual((u.display_name, u.initials), ("Asha Rao", "AR"))
        u = User(email="ravi.k@example.com", first_name="Asha")
        self.assertEqual((u.display_name, u.initials), ("Asha", "AS"))
        u = User(email="ravi.k@example.com")
        self.assertEqual((u.display_name, u.initials), ("ravi.k", "RA"))

    def test_profile_needs_login(self):
        r = self.client.get("/profile/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r["Location"])

    def test_profile_shows_user_and_updates_name(self):
        u = User.objects.create_user("u", "u@example.com", "pw", first_name="Old")
        self.client.force_login(u)
        self.assertContains(self.client.get("/profile/"), "u@example.com")
        r = self.client.post("/profile/", {"first_name": "New", "last_name": "Name"}, follow=True)
        u.refresh_from_db()
        self.assertEqual((u.first_name, u.last_name), ("New", "Name"))
        self.assertContains(r, "Name saved.")

    def test_profile_rejects_empty_first_name(self):
        u = User.objects.create_user("u", "u@example.com", "pw", first_name="Keep")
        self.client.force_login(u)
        self.client.post("/profile/", {"first_name": "", "last_name": "x"})
        u.refresh_from_db()
        self.assertEqual(u.first_name, "Keep")

    def test_password_link_depends_on_having_a_password(self):
        u = User.objects.create_user("u", "u@example.com", "pw")
        self.client.force_login(u)
        self.assertContains(self.client.get("/profile/"), "Change password")
        u.set_unusable_password()
        u.save()
        self.client.force_login(u)  # changing the password ends the old session
        r = self.client.get("/profile/")
        self.assertContains(r, "Set a password")
        self.assertNotContains(r, "Change password")

    def test_header_shows_initials_for_signed_in_users(self):
        u = User.objects.create_user("u", "u@example.com", "pw", first_name="Asha", last_name="Rao")
        self.client.force_login(u)
        self.assertContains(self.client.get("/progress/"), 'aria-label="Your profile (Asha Rao)"')

    def test_password_change_page_works(self):
        u = User.objects.create_user("u", "u@example.com", "old-pass-123")
        self.client.force_login(u)
        self.assertEqual(self.client.get("/accounts/password/change/").status_code, 200)
        self.client.post("/accounts/password/change/", {"oldpassword": "old-pass-123", "password1": "Brand-new-pass-9", "password2": "Brand-new-pass-9"})
        u.refresh_from_db()
        self.assertTrue(u.check_password("Brand-new-pass-9"))


class LogoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", "u@example.com", "pw", first_name="Asha")
        self.client.force_login(self.user)

    def test_sign_out_asks_first_and_does_not_log_out_on_a_plain_visit(self):
        r = self.client.get("/accounts/logout/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Are you sure")
        self.assertEqual(self.client.get("/progress/").status_code, 200)  # still signed in

    def test_header_and_profile_link_to_the_confirmation_page(self):
        for path in ("/progress/", "/profile/"):
            self.assertContains(self.client.get(path), 'href="/accounts/logout/"')

    def test_confirming_signs_out_and_lands_on_the_sign_in_page(self):
        r = self.client.post("/accounts/logout/")
        self.assertRedirects(r, "/accounts/login/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/progress/").status_code, 302)  # signed out


class LayoutTests(TestCase):
    def test_pages_are_not_squeezed_into_a_narrow_column(self):
        u = User.objects.create_user("u", "u@example.com", "pw")
        self.client.force_login(u)
        for path in ("/", "/progress/", "/profile/"):
            html = self.client.get(path).content.decode()
            self.assertNotIn("max-w-3xl", html, path)
            self.assertIn("max-w-[110rem]", html, path)


class GoogleDirectTests(TestCase):
    APP = {"google": {"SCOPE": ["profile", "email"], "APP": {"client_id": "id", "secret": "secret"}}}

    def test_button_is_a_form_that_goes_straight_to_google(self):
        from django.test import override_settings

        with override_settings(SOCIALACCOUNT_PROVIDERS=self.APP):
            page = self.client.get("/accounts/login/")
            self.assertContains(page, '<form method="post" action="/accounts/google/login/?process=login">')
            r = self.client.post("/accounts/google/login/?process=login")
            self.assertEqual(r.status_code, 302)  # no "You are about to sign in" page in between
            self.assertIn("accounts.google.com", r["Location"])
