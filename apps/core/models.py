"""Shared data: messages sent with the Contact and Support form (help pages, not part of F01-F22)."""
from django.conf import settings
from django.db import models


class SupportTopic(models.TextChoices):
    ACCOUNT = "account", "Account, sign-in or password"
    APPLICATIONS = "applications", "Vacancies and applications"
    FAIRS = "fairs", "Career fairs"
    AI = "ai", "AI resume tools"
    CONCERN = "concern", "Report a concern (e.g. a suspicious vacancy)"
    ACCESSIBILITY = "accessibility", "Accessibility problem"
    PRIVACY = "privacy", "My personal data"
    OTHER = "other", "Something else"


class SupportRequest(models.Model):
    """A message to the CareerBridge team. Only the Admin can read it (Administration > Support)."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        RESOLVED = "resolved", "Resolved"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="support_requests")
    name = models.CharField(max_length=100)
    email = models.EmailField()
    topic = models.CharField(max_length=20, choices=SupportTopic.choices)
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
        return f"{self.get_topic_display()} from {self.email}"

    @property
    def is_internal_link(self):
        """True for a link to a page of this site ("/jobs/12/"), which the Admin can open safely."""
        return self.page_link.startswith("/") and not self.page_link.startswith("//")
