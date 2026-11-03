from django.db import models
from django.contrib.auth.models import AbstractUser

class Usuario(AbstractUser):
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    def __str__(self):
        return self.first_name + ' ' + self.last_name + ' (' + self.username + ')'