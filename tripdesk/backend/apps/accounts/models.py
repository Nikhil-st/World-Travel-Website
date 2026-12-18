from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        AGENT = "agent", "Travel agent"
        CUSTOMER = "customer", "Customer"

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.CUSTOMER, db_index=True)
    phone = models.CharField(max_length=32, blank=True)
    # Agents can pause themselves (break / end of shift) so they stop receiving new leads.
    accepting_leads = models.BooleanField(default=True)

    @property
    def is_agent(self):
        return self.role in {self.Role.AGENT, self.Role.ADMIN}

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN or self.is_superuser
