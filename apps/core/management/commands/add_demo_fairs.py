"""Adds four published career fairs that employers can ask to join (demo data).

Run: python manage.py add_demo_fairs
Running it again does not create duplicates: fairs that already exist (same name) are skipped.
"""
from datetime import time, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import User
from apps.career_fairs.models import AgendaSession, CareerFair, FairStatus, SessionType

FAIRS = [
    {
        "name": "KL Tech & Digital Careers Expo",
        "description": "Meet software, data and cloud companies hiring interns and fresh graduates. "
                       "Bring your resume and join the hands-on workshops.",
        "days_from_today": 40, "start": time(9, 0), "end": time(17, 0),
        "venue": "Hall 3, Kuala Lumpur Convention Centre", "virtual_link": "", "capacity": 500,
        "sessions": [
            ("Keynote: Getting your first tech job", SessionType.TALK, time(9, 30), time(10, 15), "Careers, Interviews", "Main stage"),
            ("Intro to cloud with AWS", SessionType.WORKSHOP, time(11, 0), time(12, 30), "Cloud, AWS, DevOps", "Room 1"),
            ("Resume clinic for tech roles", SessionType.RESUME_CLINIC, time(14, 0), time(15, 30), "Resume, ATS", "Room 2"),
        ],
    },
    {
        "name": "Business & Finance Graduate Fair",
        "description": "A hybrid fair for business, accounting and finance graduates. Visit booths on site "
                       "or join the talks online.",
        "days_from_today": 50, "start": time(10, 0), "end": time(16, 0),
        "venue": "Dewan Serbaguna, Shah Alam", "virtual_link": "https://example.com/business-fair", "capacity": 250,
        "sessions": [
            ("Panel: Careers in consulting and banking", SessionType.PANEL, time(10, 30), time(11, 30), "Consulting, Banking", "Hall A"),
            ("Excel for business analysts", SessionType.WORKSHOP, time(13, 0), time(14, 30), "Excel, Data analysis", "Hall B"),
        ],
    },
    {
        "name": "Virtual Creative & Media Careers Day",
        "description": "An online fair for design, marketing and media students. Chat with employers, "
                       "watch portfolio reviews and learn how agencies hire.",
        "days_from_today": 35, "start": time(14, 0), "end": time(20, 0),
        "venue": "", "virtual_link": "https://example.com/creative-careers", "capacity": None,
        "sessions": [
            ("How agencies hire juniors", SessionType.TALK, time(14, 30), time(15, 15), "Marketing, Design, Careers", "Online stage"),
            ("Live portfolio review", SessionType.RESUME_CLINIC, time(16, 0), time(17, 30), "Portfolio, Design", "Online room 1"),
        ],
    },
    {
        "name": "Penang Engineering & Manufacturing Job Fair",
        "description": "Meet electronics, semiconductor and manufacturing companies in Penang hiring engineers, "
                       "technicians and interns.",
        "days_from_today": 60, "start": time(9, 0), "end": time(16, 0),
        "venue": "SPICE Arena, Bayan Lepas, Penang", "virtual_link": "", "capacity": 400,
        "sessions": [
            ("Talk: Careers in the semiconductor industry", SessionType.TALK, time(9, 30), time(10, 30), "Semiconductor, Engineering", "Hall 1"),
            ("Panel: From intern to engineer", SessionType.PANEL, time(11, 0), time(12, 0), "Internships, Engineering", "Hall 1"),
            ("Resume clinic for engineers", SessionType.RESUME_CLINIC, time(14, 0), time(15, 30), "Resume, ATS", "Hall 2"),
        ],
    },
]


class Command(BaseCommand):
    help = "Add four published career fairs that are open for employers (demo data)."

    def handle(self, *args, **options):
        today = timezone.localdate()
        admin = User.objects.filter(is_superuser=True).first()
        for data in FAIRS:
            if CareerFair.objects.filter(name=data["name"]).exists():
                self.stdout.write(f"Skipped (already exists): {data['name']}")
                continue
            fair_date = today + timedelta(days=data["days_from_today"])
            fair = CareerFair.objects.create(
                name=data["name"], description=data["description"], date=fair_date,
                start_time=data["start"], end_time=data["end"], venue=data["venue"],
                virtual_link=data["virtual_link"], registration_deadline=fair_date - timedelta(days=5),
                capacity=data["capacity"], status=FairStatus.PUBLISHED, created_by=admin)
            for title, kind, start, end, topics, location in data["sessions"]:
                AgendaSession.objects.create(fair=fair, title=title, session_type=kind, start_time=start,
                                             end_time=end, topics=topics, location=location)
            self.stdout.write(self.style.SUCCESS(f"Added: {fair.name} on {fair_date:%d %b %Y}"))
