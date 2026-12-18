from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    # Google login identifies people by email, so it must be unique.
    email = models.EmailField("email address", unique=True)
