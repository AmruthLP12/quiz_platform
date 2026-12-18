from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    # Google login identifies people by email, so it must be unique.
    email = models.EmailField("email address", unique=True)

    @property
    def display_name(self):
        """Full name if we have it, otherwise the part of the email before the @."""
        return self.get_full_name().strip() or self.email.split("@")[0]

    @property
    def initials(self):
        """One or two capital letters for the avatar circle."""
        parts = self.display_name.split()
        letters = parts[0][0] + parts[-1][0] if len(parts) > 1 else self.display_name[:2]
        return letters.upper()
