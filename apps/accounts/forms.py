from django import forms


class SignupForm(forms.Form):
    """Extra sign-up fields. allauth adds them to its own form and calls signup() after saving the user."""

    first_name = forms.CharField(max_length=150, label="First name", widget=forms.TextInput(attrs={"autocomplete": "given-name", "placeholder": "First name"}))
    last_name = forms.CharField(max_length=150, required=False, label="Last name (optional)", widget=forms.TextInput(attrs={"autocomplete": "family-name", "placeholder": "Last name"}))

    def signup(self, request, user):
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        user.save(update_fields=["first_name", "last_name"])


class ProfileForm(forms.Form):
    first_name = forms.CharField(max_length=150, label="First name")
    last_name = forms.CharField(max_length=150, required=False, label="Last name")
