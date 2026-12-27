from django.core.management.base import BaseCommand
from home.models import Doctor, User, DoctorSpecialization, DoctorPrimaryFocus


class Command(BaseCommand):
    help = "Create MindLift assessment recommendation doctors without removing existing doctors."

    def handle(self, *args, **options):
        doctors = [
            {
                "username": "dr_shoumik_barua",
                "fee": 1500,
                "first": "Shoumik",
                "last": "Barua",
                "specialization": "Clinical Psychologist",
                "focus": "Depression",
                "tags": ["depression", "anxiety", "emotional-wellbeing"],
            },
            {
                "username": "dr_arif_babu",
                "fee": 1400,
                "first": "Arif",
                "last": "Babu",
                "specialization": "Psychiatrist",
                "focus": "Depression",
                "tags": ["severe-depression", "anxiety", "psychiatric-evaluation"],
            },
            {
                "username": "dr_samir_alam",
                "fee": 1000,
                "first": "Samir",
                "last": "Alam",
                "specialization": "Psychologist",
                "focus": "Anxiety",
                "tags": ["anxiety", "stress", "panic"],
            },
            {
                "username": "dr_nazmus_sakib",
                "fee": 900,
                "first": "Nazmus",
                "last": "Sakib",
                "specialization": "Behavioral Health Psychologist",
                "focus": "Sleep",
                "tags": ["sleep", "motivation", "behavior"],
            },
            {
                "username": "dr_sabrina_rahman",
                "fee": 800,
                "first": "Sabrina",
                "last": "Rahman",
                "specialization": "Counseling Psychologist",
                "focus": "Emotional Healing",
                "tags": ["counseling", "self-esteem", "emotional-support"],
            },
            {
                "username": "dr_tania_rahman",
                "fee": 500,
                "first": "Tania",
                "last": "Rahman",
                "specialization": "Wellness Counselor",
                "focus": "Stress",
                "tags": ["wellness", "stress-prevention", "lifestyle"],
            },
            {
                "username": "dr_farah_ahmed",
                "fee": 600,
                "first": "Farah",
                "last": "Ahmed",
                "specialization": "Wellness Counselor",
                "focus": "Stress",
                "tags": ["stress-management", "self-care", "wellbeing"],
            },
            {
                "username": "dr_mehnaz_sultana",
                "fee": 750,
                "first": "Mehnaz",
                "last": "Sultana",
                "specialization": "Counseling Psychologist",
                "focus": "Emotional Healing",
                "tags": ["personal-growth", "coping", "confidence"],
            },
        ]

        for item in doctors:
            user, created = User.objects.get_or_create(
                username=item["username"],
                defaults={
                    "first_name": item["first"],
                    "last_name": item["last"],
                    "email": f'{item["username"]}@mindlift.com',
                    "role": "doctor",
                    "is_verified": True,
                },
            )

            if created:
                user.set_password("Doctor123!@#")
                user.save()

            doctor, _ = Doctor.objects.get_or_create(
                user=user,
                defaults={
                    "name": f'Dr. {item["first"]} {item["last"]}',
                    "qualification": item["specialization"],
                    "years_of_experience": 5,
                    "expertise_tags": item["tags"],
                    "bio": f'Dr. {item["first"]} {item["last"]} is a {item["specialization"]}.',
                    "consultation_fee": item["fee"],
                    "is_available": True,
                    "available_online": True,
                },
            )

            # Ensure name/data exists even if doctor was already created
            doctor.name = f'Dr. {item["first"]} {item["last"]}'
            doctor.expertise_tags = item["tags"]
            doctor.save()

            specialization, _ = DoctorSpecialization.objects.get_or_create(
                value=item["specialization"].lower().replace(" ", "_"),
                defaults={"label": item["specialization"]},
            )
            doctor.specializations.add(specialization)

            focus, _ = DoctorPrimaryFocus.objects.get_or_create(
                value=item["focus"].lower().replace(" ", "_"),
                defaults={"label": item["focus"]},
            )
            doctor.primary_focuses.add(focus)

        self.stdout.write(
            self.style.SUCCESS(
                "MindLift assessment doctors created/updated. Existing doctors were preserved."
            )
        )
