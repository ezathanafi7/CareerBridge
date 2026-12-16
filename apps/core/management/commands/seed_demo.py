"""Fill an empty database with demo data for presentations:  python manage.py seed_demo

All demo accounts use the password shown at the end and an @demo.test email address.
"""
from datetime import time, timedelta

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Company, EducationLevel, Industry, Role, User
from apps.accounts.services import create_profile_for, save_resume
from apps.applications.models import ApplicationStatus
from apps.applications.services import change_status, submit_application
from apps.career_fairs.models import (AgendaSession, BoothPurpose, CareerFair, FairParticipation, FairStatus,
                                      ParticipationStatus, SessionType)
from apps.core.choices import FieldOfStudy
from apps.core.pdf import build_resume_pdf
from apps.jobs.models import JobPosting, JobStatus, JobType

PASSWORD = "Demo@12345"

AINA_RESUME = """AINA SOFEA BINTI RAHMAN
aina.sofea@demo.test | 012-345 6789 | Kuala Lumpur

SUMMARY
Final-year software engineering student who enjoys building web applications.

SKILLS
Python, Django, HTML, CSS, SQL, Git

EXPERIENCE
Intern, Web Unit, Kolej Digital Sdn Bhd (Jun 2025 - Aug 2025)
- Built 3 internal web forms with Django
- Fixed bugs in the student portal

PROJECTS
- Library booking system using Django and MySQL
- Personal portfolio website with HTML and CSS

EDUCATION
Bachelor of Information Technology (Hons) in Software Engineering, UniKL MIIT, expected 2026
"""

HAZIQ_RESUME = """Muhammad Haziq bin Azman
haziq@demo.test
Business student. I am hardworking and like working with people.
I have used Excel and PowerPoint for assignments and was treasurer of the business club.
Diploma in Business Studies, UniKL Business School.
"""


class Command(BaseCommand):
    help = "Create demo accounts, vacancies, a career fair and applications."

    @transaction.atomic
    def handle(self, *args, **options):
        if User.objects.filter(email__endswith="@demo.test").exists():
            self.stdout.write(self.style.WARNING("Demo data already exists. Delete db.sqlite3 and migrate to start again."))
            return
        today = timezone.localdate()

        def make_user(email, name, role, company_name=""):
            user = User.objects.create_user(email=email, password=PASSWORD, full_name=name, role=role)
            create_profile_for(user, company_name)
            return user

        # --- accounts ---
        User.objects.create_superuser(email="admin@demo.test", password=PASSWORD, full_name="Portal Admin")
        aina = make_user("aina@demo.test", "Aina Sofea binti Rahman", Role.JOB_SEEKER)
        haziq = make_user("haziq@demo.test", "Muhammad Haziq bin Azman", Role.JOB_SEEKER)
        tech = make_user("techverse@demo.test", "Farah Lim", Role.EMPLOYER, "TechVerse Sdn Bhd")
        green = make_user("greenleaf@demo.test", "Daniel Wong", Role.EMPLOYER, "GreenLeaf Consulting")

        for user, data in (
            (aina, dict(phone="012-345 6789", location="Kuala Lumpur", education_level=EducationLevel.DEGREE,
                        institution="UniKL MIIT", field_of_study=FieldOfStudy.COMPUTING,
                        skills="Python, Django, HTML, CSS, SQL, Git",
                        experience_summary="Final-year software engineering student with a web development internship.")),
            (haziq, dict(phone="013-222 3344", location="Shah Alam", education_level=EducationLevel.DIPLOMA,
                         institution="UniKL Business School", field_of_study=FieldOfStudy.BUSINESS,
                         skills="Excel, PowerPoint, Communication")),
        ):
            profile = user.jobseeker_profile
            for key, value in data.items():
                setattr(profile, key, value)
            profile.save()
        aina_resume = save_resume(aina.jobseeker_profile,
                                  ContentFile(build_resume_pdf("Aina resume", AINA_RESUME), name="aina_resume.pdf"))
        save_resume(haziq.jobseeker_profile,
                    ContentFile(build_resume_pdf("Haziq resume", HAZIQ_RESUME), name="haziq_resume.pdf"))

        Company.objects.filter(user=tech).update(
            industry=Industry.TECHNOLOGY, contact_email="hr@techverse.demo.test", phone="03-2711 0000",
            location="Cyberjaya, Selangor", website="https://example.com",
            description="TechVerse builds cloud software for Malaysian SMEs and runs a yearly graduate programme.")
        Company.objects.filter(user=green).update(
            industry=Industry.FINANCE, contact_email="careers@greenleaf.demo.test", location="Kuala Lumpur",
            description="GreenLeaf is a business and sustainability consultancy serving ASEAN clients.")
        tech_co, green_co = Company.objects.get(user=tech), Company.objects.get(user=green)

        # --- vacancies ---
        def job(company, title, skills, field, job_type=JobType.FULL_TIME, status=JobStatus.PUBLISHED, days=30,
                location="Kuala Lumpur", salary=(None, None)):
            return JobPosting.objects.create(
                employer=company, title=title, skills_required=skills, field_of_study=field, job_type=job_type,
                status=status, location=location, closing_date=today + timedelta(days=days),
                salary_min=salary[0], salary_max=salary[1],
                description=f"Join {company.company_name} as a {title}. You will work with a friendly team on real "
                            f"projects and learn from experienced mentors.",
                requirements="Degree or diploma in a related field. Fresh graduates are welcome to apply.")

        backend = job(tech_co, "Junior Backend Developer", "Python, Django, REST API, PostgreSQL, Docker",
                      FieldOfStudy.COMPUTING, location="Cyberjaya", salary=(3500, 4500))
        intern = job(tech_co, "Software Engineering Intern", "Python, Git, HTML, CSS", FieldOfStudy.COMPUTING,
                     JobType.INTERNSHIP, location="Cyberjaya", salary=(1200, 1500))
        frontend = job(tech_co, "Frontend Developer", "JavaScript, React, HTML, CSS, Figma", FieldOfStudy.COMPUTING,
                       location="Cyberjaya", salary=(3800, 5000))
        job(tech_co, "Data Analyst", "SQL, Python, Power BI, Excel", FieldOfStudy.COMPUTING, days=20)
        job(tech_co, "DevOps Engineer (draft)", "Docker, Kubernetes, Linux, AWS", FieldOfStudy.COMPUTING,
            status=JobStatus.DRAFT)
        analyst = job(green_co, "Business Analyst Trainee", "Excel, PowerPoint, Communication, Data Analysis",
                      FieldOfStudy.BUSINESS, JobType.CONTRACT, salary=(2800, 3300))
        job(green_co, "Marketing Executive", "Social Media, Copywriting, Canva, Communication", FieldOfStudy.BUSINESS)

        # --- applications ---
        application = submit_application(intern, aina.jobseeker_profile, aina_resume,
                                         "I would love to grow as a developer in your team.")
        change_status(application, ApplicationStatus.SHORTLISTED, tech)
        submit_application(analyst, haziq.jobseeker_profile, haziq.jobseeker_profile.profile_resume)

        # --- career fair ---
        admin = User.objects.get(email="admin@demo.test")
        fair = CareerFair.objects.create(
            name="UniKL MIIT Career Fair", description="Meet employers hiring computing and business graduates, "
            "join workshops and get your resume checked.", date=today + timedelta(days=30),
            start_time=time(9, 0), end_time=time(17, 0), venue="Dewan Besar, UniKL MIIT, Kuala Lumpur",
            registration_deadline=today + timedelta(days=25), capacity=300, status=FairStatus.PUBLISHED,
            created_by=admin)
        for title, kind, start, end, topics, speaker in (
            ("Opening talk: Careers in tech", SessionType.TALK, time(9, 30), time(10, 15), "Careers, Cloud", "Farah Lim"),
            ("Hands-on Docker workshop", SessionType.WORKSHOP, time(11, 0), time(12, 30), "Docker, DevOps, Linux", "TechVerse engineers"),
            ("Resume clinic", SessionType.RESUME_CLINIC, time(14, 0), time(15, 0), "Resume, ATS", "UniKL Career Centre"),
            ("Panel: Life as a consultant", SessionType.PANEL, time(15, 30), time(16, 30), "Consulting, Communication", "GreenLeaf partners"),
        ):
            AgendaSession.objects.create(fair=fair, title=title, session_type=kind, start_time=start, end_time=end,
                                         topics=topics, speaker=speaker, location="Hall A")
        tech_part = FairParticipation.objects.create(
            fair=fair, company=tech_co, booth_purpose=BoothPurpose.HIRING,
            roles_offered="Backend Developer, Frontend Developer, Intern",
            required_skills="Python, Django, JavaScript, Docker", field_of_study=FieldOfStudy.COMPUTING,
            status=ParticipationStatus.APPROVED, booth_number="A1", decided_at=timezone.now())
        tech_part.linked_vacancies.set([backend, intern, frontend])
        FairParticipation.objects.create(
            fair=fair, company=green_co, booth_purpose=BoothPurpose.GRADUATE, roles_offered="Business Analyst Trainee",
            required_skills="Excel, Communication", field_of_study=FieldOfStudy.BUSINESS)
        CareerFair.objects.create(
            name="Virtual Internship Week", description="Online talks and booths for internship seekers.",
            date=today + timedelta(days=60), start_time=time(10, 0), end_time=time(16, 0),
            virtual_link="https://example.com/virtual-fair", registration_deadline=today + timedelta(days=55),
            created_by=admin)

        self.stdout.write(self.style.SUCCESS("Demo data created. Log in with any of these (password: %s):" % PASSWORD))
        for email, role in (("admin@demo.test", "Admin"), ("aina@demo.test", "Job seeker (computing)"),
                            ("haziq@demo.test", "Job seeker (business)"), ("techverse@demo.test", "Employer"),
                            ("greenleaf@demo.test", "Employer")):
            self.stdout.write(f"  {email:<22} {role}")
