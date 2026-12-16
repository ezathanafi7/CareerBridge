"""Tests for the shared pieces in apps.core."""
from django.test import TestCase
from django.urls import reverse

from apps.core.testing import make_employer, make_jobseeker

from .skills import clean_skills_text, mentioned_in, skill_overlap


class SkillsTests(TestCase):
    def test_clean_and_compare(self):
        self.assertEqual(clean_skills_text("Python,  django , python,JS"), ["Python", "django", "JS"])
        result = skill_overlap("Python, JavaScript, SQL", "python, js")
        self.assertEqual((result["score"], result["missing"]), (67, ["sql"]))

    def test_mentioned_in_uses_whole_words_and_aliases(self):
        self.assertTrue(mentioned_in("Built apps in React.js and Node", "React"))
        self.assertTrue(mentioned_in("Wrote C# services", "C#"))
        self.assertFalse(mentioned_in("Javanese culture club", "Java"))


class PagesTests(TestCase):
    def test_home_and_role_dashboards(self):
        self.assertEqual(self.client.get(reverse("core:home")).status_code, 200)
        self.client.force_login(make_jobseeker())
        self.assertTemplateUsed(self.client.get(reverse("core:dashboard")), "core/dashboard_jobseeker.html")
        self.client.force_login(make_employer())
        self.assertTemplateUsed(self.client.get(reverse("core:dashboard")), "core/dashboard_employer.html")
