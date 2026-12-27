"""F24 Report a Concern: the reports that users send to the Admin."""
from django.conf import settings
from django.db import models


class ConcernReport(models.Model):
    """A suspicious vacancy or behaviour reported by a user. Only the Admin can read it (Administration > Concerns)."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        RESOLVED = "resolved", "Resolved"

    # Empty when the person was not signed in
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="concern_reports")
    name = models.CharField(max_length=100)
    email = models.EmailField()
    page_link = models.CharField(max_length=300, blank=True, help_text="Optional link to the page it is about.")
    message = models.TextField(max_length=2000)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Concern from {self.email}"

    @property
    def is_internal_link(self):
        """True for a link to a page of this site ("/jobs/12/"), which the Admin can open safely."""
        return self.page_link.startswith("/") and not self.page_link.startswith(("//", "/\\"))
