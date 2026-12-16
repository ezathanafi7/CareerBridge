"""Tests for Module 1 - Account and Access (F01 - F05)."""
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.testing import PASSWORD, make_admin, make_employer, make_job, make_jobseeker, pdf_upload

from .models import Company, JobSeekerProfile, Role, User


class RegisterTests(TestCase):
    url = reverse("accounts:register")

    def setUp(self):
        cache.clear()  # the sign-up rate limit counts in the cache

    def post(self, **overrides):
        data = {"role": Role.JOB_SEEKER, "full_name": "Aina", "email": "Aina@Example.com",
                "password1": PASSWORD, "password2": PASSWORD, "company_name": ""}
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_job_seeker_registration_creates_profile_and_hashes_password(self):
        response = self.post()
        self.assertRedirects(response, reverse("accounts:login"))
        user = User.objects.get(email="aina@example.com")  # email stored in lowercase
        self.assertEqual(user.role, Role.JOB_SEEKER)
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertTrue(JobSeekerProfile.objects.filter(user=user).exists())

    def test_employer_needs_company_name(self):
        response = self.post(role=Role.EMPLOYER)
        self.assertContains(response, "Enter your company name.")
        self.post(role=Role.EMPLOYER, company_name="Acme")
        self.assertEqual(Company.objects.get().company_name, "Acme")

    def test_duplicate_email_rejected(self):
        self.post()
        response = self.post(email="AINA@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 1)

    def test_cannot_register_as_admin(self):
        response = self.post(role=Role.ADMIN)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.exists())


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = make_jobseeker(email="siti@example.com")

    def login(self, email="siti@example.com", password=PASSWORD):
        return self.client.post(reverse("accounts:login"), {"email": email, "password": password})

    def test_login_opens_dashboard(self):
        self.assertRedirects(self.login(), reverse("core:dashboard"))

    def test_admin_dashboard_after_login(self):
        make_admin()
        response = self.login("admin@example.com")
        self.assertRedirects(response, reverse("core:dashboard"), target_status_code=302)

    def test_wrong_password_message_does_not_say_which_field(self):
        response = self.login(password="wrong")
        self.assertContains(response, "Invalid email or password.")
        response = self.login(email="nobody@example.com")
        self.assertContains(response, "Invalid email or password.")

    def test_deactivated_account_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        response = self.login()
        self.assertContains(response, "deactivated")
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(AXES_ENABLED=True)
    def test_lockout_after_five_failures(self):
        for _ in range(4):
            self.assertEqual(self.login(password="wrong").status_code, 200)
        self.assertEqual(self.login(email="SITI@example.com", password="wrong").status_code, 429)
        self.assertEqual(self.login().status_code, 429)  # even the right password is refused for now

    def test_sign_up_rate_limit(self):
        cache.clear()
        for _ in range(6):
            response = self.client.post(reverse("accounts:register"), {})
        self.assertEqual(response.status_code, 429)

    def test_logout_ends_session_and_protects_pages(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        response = self.client.get(reverse("accounts:profile"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:profile')}")


class ProfileTests(TestCase):
    def setUp(self):
        self.user = make_jobseeker(with_resume=False)
        self.client.force_login(self.user)

    def data(self, **extra):
        data = {"full_name": "Siti", "education_level": "degree", "field_of_study": "computing",
                "skills": "Python,  django , python", "phone": "", "location": "", "institution": "",
                "experience_summary": "", "linkedin_url": ""}
        data.update(extra)
        return data

    def test_update_profile_and_upload_resume(self):
        response = self.client.post(reverse("accounts:profile"), self.data(resume=pdf_upload()))
        self.assertRedirects(response, reverse("accounts:profile"))
        profile = JobSeekerProfile.objects.get(user=self.user)
        self.assertEqual(profile.skills, "Python, django")  # tidied and de-duplicated
        self.assertIn("Django", profile.profile_resume.extracted_text)

    def test_replacing_resume_keeps_one_profile_resume(self):
        self.client.post(reverse("accounts:profile"), self.data(resume=pdf_upload()))
        self.client.post(reverse("accounts:profile"), self.data(resume=pdf_upload(name="new.pdf")))
        profile = JobSeekerProfile.objects.get(user=self.user)
        self.assertEqual(profile.resumes.count(), 2)
        self.assertEqual(profile.profile_resume.original_name, "new.pdf")

    def test_rejects_non_pdf_and_large_files(self):
        fake = SimpleUploadedFile("cv.pdf", b"not a pdf", content_type="application/pdf")
        response = self.client.post(reverse("accounts:profile"), self.data(resume=fake))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(JobSeekerProfile.objects.get(user=self.user).resumes.exists())
        with self.settings(RESUME_MAX_BYTES=10):
            response = self.client.post(reverse("accounts:profile"), self.data(resume=pdf_upload()))
        self.assertFalse(JobSeekerProfile.objects.get(user=self.user).resumes.exists())

    def test_required_fields(self):
        response = self.client.post(reverse("accounts:profile"), self.data(skills="", field_of_study=""))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)

    def test_employer_cannot_open_jobseeker_profile_page(self):
        self.client.force_login(make_employer())
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 403)


class CompanyProfileTests(TestCase):
    def test_update_company_and_logo_rules(self):
        employer = make_employer()
        self.client.force_login(employer)
        data = {"company_name": "Acme", "industry": "technology", "description": "Hi", "contact_email": "a@b.com",
                "location": "KL", "phone": "", "website": ""}
        bad_logo = SimpleUploadedFile("logo.gif", b"GIF89a", content_type="image/gif")
        response = self.client.post(reverse("accounts:company"), {**data, "logo": bad_logo})
        self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse("accounts:company"), data)
        self.assertRedirects(response, reverse("accounts:company"))
        self.assertEqual(Company.objects.get(user=employer).company_name, "Acme")


class ResumeAccessTests(TestCase):
    def test_only_owner_admin_or_receiving_employer_can_open_resume(self):
        from apps.applications.services import submit_application

        seeker = make_jobseeker()
        resume = seeker.jobseeker_profile.profile_resume
        url = reverse("accounts:resume", args=[resume.id])
        employer, other_employer = make_employer(), make_employer(company_name="Other")

        self.client.force_login(other_employer)
        self.assertEqual(self.client.get(url).status_code, 404)
        submit_application(make_job(employer), seeker.jobseeker_profile, resume)
        self.client.force_login(employer)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(seeker)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(make_admin())
        self.assertEqual(self.client.get(url).status_code, 200)
