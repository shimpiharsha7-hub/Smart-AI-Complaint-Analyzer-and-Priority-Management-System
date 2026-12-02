"""Creates DEMO data for presentations. Every complaint is submitted through the real
service layer, so AI predictions, timelines, notifications and audit logs are genuine
outputs of the application. The people and complaints themselves are fictional."""
import os
import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import AdminProfile, StaffProfile, StudentProfile, User
from complaints import services
from complaints.models import Complaint, ComplaintAssignment, ComplaintUpdate, Status
from core.models import AllowedEmailDomain, Department, SystemSetting

DOMAIN = "mmpolytechnic.com"

DEPARTMENTS = [
    ("AIML", "Artificial Intelligence & Machine Learning", "AI & ML department labs, classrooms and GPU systems."),
    ("AR", "Automation & Robotics", "Automation and robotics labs and classrooms."),
    ("AE", "Automobile Engineering", "Automobile workshop, engine lab and classrooms."),
    ("CO", "Computer Engineering", "Computer labs, servers, network and classrooms of the Computer department."),
    ("EE", "Electrical Engineering", "Electrical labs and classrooms; campus electrical maintenance."),
    ("EJ", "Electronics Engineering", "Electronics labs, equipment and classrooms."),
    ("ME", "Mechanical Engineering", "Mechanical workshop, labs and classrooms."),
    ("MK", "Mechatronics Engineering", "Mechatronics labs and classrooms."),
    ("SH", "Science & Humanities", "First-year science labs (physics, chemistry) and humanities."),
    ("LIB", "Library", "Central library, reading room and digital library."),
    ("ADM", "Administrative Department", "Office, accounts, scholarships, buildings, canteen, water, sanitation, "
                                         "transport and security."),
]

# HOD accounts (role: HOD) and the departments each one manages
ADMINS = [
    ("hod_aiml", "Dr. Meera Kulkarni", "HOD - AI & ML", ["AIML"]),
    ("hod_co", "Prof. Sanjay Deshpande", "HOD - Computer Engineering", ["CO"]),
    ("hod_ee", "Prof. Anita Deshmukh", "HOD - Electrical & Electronics", ["EE", "EJ"]),
    ("hod_mech", "Prof. Rajesh Patil", "HOD - Mechanical, Automobile, Mechatronics, Automation & Robotics",
     ["ME", "AE", "MK", "AR"]),
    ("hod_sh", "Dr. Sunita Jadhav", "HOD - Science & Humanities", ["SH"]),
    ("hod_admin", "Mr. Vijay Kale", "Office Superintendent - Administration & Library", ["ADM", "LIB"]),
]

STAFF = [
    ("staff_aiml1", "Rohan Joshi", "Lab Assistant", "AIML"),
    ("staff_co1", "Sneha Iyer", "System Administrator", "CO"),
    ("staff_co2", "Amit Pawar", "Lab Assistant", "CO"),
    ("staff_ee1", "Vikram Singh", "Electrician", "EE"),
    ("staff_ej1", "Pooja Shinde", "Lab Assistant", "EJ"),
    ("staff_me1", "Prakash Rao", "Workshop Instructor", "ME"),
    ("staff_mk1", "Nikhil More", "Lab Technician", "MK"),
    ("staff_sh1", "Ganesh Bhosale", "Lab Assistant", "SH"),
    ("staff_lib1", "Kavita Nair", "Librarian", "LIB"),
    ("staff_adm1", "Suresh Gaikwad", "Maintenance Supervisor", "ADM"),
    ("staff_adm2", "Farah Shaikh", "Office Assistant", "ADM"),
]

STUDENTS = [
    ("student1", "Aarav Sharma", "CO"), ("student2", "Diya Mehta", "AIML"),
    ("student3", "Kabir Verma", "EE"), ("student4", "Isha Pawar", "MK"), ("student5", "Neel Kapoor", "ME"),
]

# (student, dept, title, description, days_ago, outcome)  outcome: None | assign | progress | resolve | reject
COMPLAINTS = [
    ("student1", "CO", "Sparking from switch board in Lab 3",
     "The main switch board in computer lab 3 is giving sparks when we switch on the computers. A burning smell is also "
     "there. Around 40 students use this lab every day. Please fix it before someone gets hurt.", 2, "progress"),
    ("student2", "CO", "Python not installed on lab computers",
     "In computer lab 2 most systems do not have Python and VS Code installed. We have our practical exam next "
     "week and cannot practise.", 6, "resolve"),
    ("student1", "CO", "WiFi not working in Computer department",
     "The WiFi in the Computer department building has no internet since Monday. We cannot access the LMS or submit assignments.",
     12, "resolve"),
    ("student2", "CO", "Projector in room 204 is very dim",
     "The projector in classroom 204 is very dim and students at the back cannot read the slides.", 20, "resolve"),
    ("student1", "CO", "Keyboard keys missing on system 14",
     "On system 14 in the programming lab a few keyboard keys are missing. Minor issue, only my seat.", 35, "resolve"),
    ("student2", "AIML", "Lab server down, cannot login",
     "Cannot login to our lab accounts in the AI and ML lab. The domain server shows an error. Whole batch affected "
     "and our project review is tomorrow.", 1, None),
    ("student1", "AIML", "Not enough working computers in project lab",
     "Only about half of the computers in the project lab work, three students share one system during practicals.",
     44, "resolve"),
    ("student3", "EE", "Fans not working in EE classroom",
     "Four ceiling fans in Electrical classroom 105 are not working. It is very hot during afternoon lectures.", 9, "resolve"),
    ("student3", "EE", "Exposed live wires near the lab door",
     "There are open live wires hanging near the door of the electrical machines lab. Anyone can touch them, it is "
     "dangerous.", 0, None),
    ("student3", "EJ", "UPS backup not working",
     "The UPS in the electronics lab does not work, all systems shut down whenever power goes and we lose our work.",
     27, "resolve"),
    ("student5", "ME", "Lathe machine guard broken",
     "The safety guard of lathe machine number 3 in the workshop is broken. Students can get injured while "
     "operating it.", 3, "assign"),
    ("student5", "MK", "Workshop lights flickering",
     "Tube lights in the mechanical workshop keep flickering. It strains the eyes during practical sessions.", 50,
     "resolve"),
    ("student4", "ADM", "Ceiling plaster falling in corridor",
     "Pieces of ceiling plaster are falling in the second floor corridor of the main building. It can hit someone.",
     4, "progress"),
    ("student4", "ADM", "Broken tiles near main staircase",
     "Several floor tiles near the main staircase are broken and loose. Many people trip there every day.", 16,
     "resolve"),
    ("student4", "SH", "Wall paint peeling in drawing hall",
     "The paint on the walls of the drawing hall is peeling. Not urgent, but please look into it.", 70, "resolve"),
    ("student1", "ADM", "Insect found in canteen food",
     "I found an insect in the rice served at the college canteen today. Several students complained of stomach "
     "pain after lunch.", 1, "assign"),
    ("student2", "ADM", "No water in girls hostel",
     "There is no water supply in the girls hostel since morning. The entire hostel block is affected.", 5, "resolve"),
    ("student3", "ADM", "Washrooms very dirty on ground floor",
     "The ground floor washrooms are not cleaned regularly and smell very bad. Please arrange cleaning.", 14,
     "resolve"),
    ("student5", "ADM", "College bus always late on route 4",
     "The morning college bus on route 4 is late by 30 minutes almost every day, we miss the first lecture.", 22,
     "resolve"),
    ("student4", "ADM", "Bus driver using phone while driving",
     "The driver of the evening return bus was using his phone while driving on the highway. This is very unsafe.",
     8, "resolve"),
    ("student2", "LIB", "Library closes too early during exams",
     "The central library closes at 5 pm. Please extend the timing during the exam period.", 40, "reject"),
    ("student1", "LIB", "Required reference books not available",
     "Only two copies of the Data Structures reference book are available in the library for 120 students.", 60,
     "resolve"),
    ("student3", "ADM", "Drinking water cooler not working",
     "The water cooler near the library gives warm water and the RO purifier seems to be out of order.", 3, None),
    ("student5", "ADM", "Stagnant water and mosquitoes behind hostel",
     "There is stagnant water behind the boys hostel and a lot of mosquitoes. Students are worried about dengue.",
     11, "progress"),
    ("student4", "ADM", "Scholarship amount not credited",
     "My scholarship amount for last semester has not been credited yet. The form was approved months ago.", 33,
     "resolve"),
    ("student2", "ADM", "Security guard absent at hostel gate at night",
     "There is no security guard at the girls hostel gate after 10 pm and we saw a stranger roaming near the "
     "building.", 2, "assign"),
]

# Admin corrections that demonstrate the human-in-the-loop review
CORRECTIONS = {
    "Insect found in canteen food": ("Canteen", "HIGH", "Food safety risk: several students reported stomach pain."),
    "Lathe machine guard broken": ("Infrastructure", "HIGH", "Machine safety issue."),
}

STAFF_FOR = {"AIML": ["staff_aiml1"], "CO": ["staff_co1", "staff_co2"], "EE": ["staff_ee1"], "EJ": ["staff_ej1"],
             "ME": ["staff_me1"], "MK": ["staff_mk1"], "SH": ["staff_sh1"], "LIB": ["staff_lib1"],
             "ADM": ["staff_adm1", "staff_adm2"]}


class Command(BaseCommand):
    help = "Create DEMO departments, accounts and complaints (fictional data for demonstrations)."

    def add_arguments(self, parser):
        parser.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", "Demo@2026"))

    @transaction.atomic
    def handle(self, *args, **opts):
        if User.objects.filter(username="hod_co").exists():
            self.stdout.write("Demo data already present - skipping.")
            return
        pw = opts["password"]
        rnd = random.Random(7)
        AllowedEmailDomain.objects.get_or_create(domain=DOMAIN)
        s = SystemSetting.load()
        if not s.support_email:
            s.college_short_name = "MMP"
            s.support_email = f"helpdesk@{DOMAIN}"
            s.address = "Thergaon, Pune"
            s.save()

        depts = {}
        for code, name, desc in DEPARTMENTS:
            depts[code], _ = Department.objects.get_or_create(code=code, defaults={"name": name, "description": desc})

        if not User.objects.filter(role=User.Role.SUPERADMIN).exists():
            User.objects.create_superuser("superadmin", f"superadmin@{DOMAIN}", pw, full_name="System Administrator")

        for i, (u, name, desig, codes) in enumerate(ADMINS, 1):
            user = User.objects.create_user(u, f"{u}@{DOMAIN}", pw, full_name=name, role=User.Role.ADMIN,
                                            phone=f"98200000{i:02d}")
            prof = AdminProfile.objects.create(user=user, employee_id=f"ADM{i:03d}", designation=desig)
            prof.departments.set([depts[c] for c in codes])
        staff = {}
        for i, (u, name, desig, code) in enumerate(STAFF, 1):
            user = User.objects.create_user(u, f"{u}@{DOMAIN}", pw, full_name=name, role=User.Role.STAFF,
                                            phone=f"98210000{i:02d}")
            StaffProfile.objects.create(user=user, employee_id=f"STF{i:03d}", department=depts[code], designation=desig)
            staff[u] = user
        students = {}
        for i, (u, name, code) in enumerate(STUDENTS, 1):
            user = User.objects.create_user(u, f"{u}@{DOMAIN}", pw, full_name=name, role=User.Role.STUDENT,
                                            phone=f"98220000{i:02d}")
            StudentProfile.objects.create(user=user, enrollment_no=f"2024{code}{i:03d}", department=depts[code],
                                          year_of_study=rnd.choice([1, 2, 3]))
            students[u] = user

        admin_for = {}
        for u, _, _, codes in ADMINS:
            for c in codes:
                admin_for[c] = User.objects.get(username=u)

        now = timezone.now()
        for student, code, title, desc, days, outcome in COMPLAINTS:
            c = services.submit_complaint(None, students[student], title, desc, depts[code])
            created = now - timedelta(days=days, hours=rnd.randint(1, 8))
            Complaint.objects.filter(pk=c.pk).update(created_at=created)
            ComplaintUpdate.objects.filter(complaint=c).update(created_at=created)
            c.refresh_from_db()
            if outcome is None:
                continue
            admin = admin_for[code]
            if title in CORRECTIONS:
                cat, pri, why = CORRECTIONS[title]
                services.review_prediction(None, c, admin, cat, pri, why)
                c.refresh_from_db()
            elif outcome != "reject" and rnd.random() < 0.5:
                services.review_prediction(None, c, admin, c.category, c.priority, "")
            st = staff[rnd.choice(STAFF_FOR[code])]
            services.assign_complaint(None, c, st, admin, "Please inspect and update.")
            t_assign = created + timedelta(hours=rnd.randint(1, 6))
            ComplaintAssignment.objects.filter(complaint=c).update(assigned_at=t_assign)
            ComplaintUpdate.objects.filter(complaint=c, kind__in=["ASSIGNED", "REVIEW"]).update(created_at=t_assign)
            c.refresh_from_db()
            t_prog = t_assign
            if outcome in ("progress", "resolve", "reject"):
                services.staff_update(None, c, st, Status.IN_PROGRESS, "Inspected the issue and started work.")
                t_prog = min(t_assign + timedelta(hours=rnd.randint(1, 10)), now - timedelta(hours=2))
                ComplaintUpdate.objects.filter(complaint=c, new_status="IN_PROGRESS").update(created_at=t_prog)
                c.refresh_from_db()
            if outcome == "resolve":
                limit = {"HIGH": 20, "MEDIUM": 60, "LOW": 150}[c.priority]
                t_res = min(t_prog + timedelta(hours=rnd.randint(2, limit + 30)), now - timedelta(minutes=30))
                services.staff_update(None, c, st, Status.RESOLVED, "Work completed and verified. Issue resolved.")
                Complaint.objects.filter(pk=c.pk).update(resolved_at=t_res)
                ComplaintUpdate.objects.filter(complaint=c, new_status="RESOLVED").update(created_at=t_res)
            if outcome == "reject":
                services.staff_update(None, c, st, Status.REJECTED,
                                      "Library timings are fixed by the university; forwarded as a suggestion.")
                t_rej = t_prog + timedelta(hours=5)
                ComplaintUpdate.objects.filter(complaint=c, new_status="REJECTED").update(created_at=t_rej)
        self.stdout.write(self.style.SUCCESS(
            f"Demo data created: {len(DEPARTMENTS)} departments, {len(ADMINS)} HODs, {len(STAFF)} staff, "
            f"{len(STUDENTS)} students, {len(COMPLAINTS)} complaints. Password for all demo accounts: {pw}"))
