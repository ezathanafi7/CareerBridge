"""Choice lists used by more than one module, kept in one place so they always match."""
from django.db import models


class FieldOfStudy(models.TextChoices):
    COMPUTING = "computing", "Computing and IT"
    ENGINEERING = "engineering", "Engineering"
    BUSINESS = "business", "Business and Management"
    FINANCE = "finance", "Finance and Accounting"
    HEALTH = "health", "Health Sciences"
    EDUCATION = "education", "Education"
    DESIGN = "design", "Arts and Design"
    SCIENCE = "science", "Science"
    OTHER = "other", "Other"
