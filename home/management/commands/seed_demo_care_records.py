import json
from datetime import datetime, timedelta
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from home.models import User, Doctor, Appointment, Consultation, Prescription, DailyTask

class Command(BaseCommand):
    help = 'Seeds controlled demo care data for the September presentation'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Actually apply the changes to the database')

    @transaction.atomic
    def handle(self, *args, **options):
        if not options['apply']:
            self.stdout.write(self.style.WARNING("Running in dry-run mode. Use --apply to execute changes."))
            return

        target_mappings = [
            {'patient_id': 8, 'doctor_name': 'Adnan', 'appt_id': 2},
            {'patient_id': 27, 'doctor_name': 'Shakil', 'appt_id': 28},
            {'patient_id': 28, 'doctor_name': 'Mehnaz', 'appt_id': 47},
            {'patient_id': 29, 'doctor_name': 'Tania', 'appt_id': 55},
        ]

        # Ensure correct task end_date calculation for September 30
        import datetime as dt_module
        today = dt_module.datetime(2026, 8, 15, tzinfo=dt_module.timezone.utc).date()
        target_end_date = dt_module.datetime(2026, 9, 30, tzinfo=dt_module.timezone.utc).date()
        duration_days = (target_end_date - today).days + 1  # 47 days

        # We must extend the duration limit dynamically in logic just in case, but it's handled in the model already if we override validation.

        for mapping in target_mappings:
            patient = User.objects.filter(id=mapping['patient_id'], role='patient').first()
            doctor = Doctor.objects.filter(user__first_name__icontains=mapping['doctor_name']).first()
            appt = Appointment.objects.filter(id=mapping['appt_id'], status='completed').first()

            if not patient or not doctor or not appt:
                self.stdout.write(self.style.ERROR(f"Mapping failed for {mapping}. Aborting."))
                raise Exception(f"Mapping failed for {mapping}")
                
            if appt.patient != patient or appt.doctor != doctor:
                 self.stdout.write(self.style.ERROR(f"Appointment {appt.id} mismatch. Expected P:{patient.id} D:{doctor.id}, Got P:{appt.patient.id} D:{appt.doctor.id}. Aborting."))
                 raise Exception("Appointment mismatch")

            # 1. Ensure Consultation exists
            consultation = Consultation.objects.filter(appointment=appt).first()
            if not consultation:
                consultation = Consultation.objects.create(
                    appointment=appt,
                    status='completed',
                    room_name=f'demo_room_{appt.id}',
                    started_at=appt.appointment_date,
                    completed_at=appt.appointment_date + timedelta(minutes=30)
                )
                self.stdout.write(self.style.SUCCESS(f"Created Consultation for Appointment {appt.id}"))
            else:
                self.stdout.write(self.style.SUCCESS(f"Reused Consultation {consultation.id} for Appointment {appt.id}"))

            # 2. Ensure exactly one demo prescription
            prescription = Prescription.objects.filter(consultation=consultation).first()
            if not prescription:
                prescription = Prescription.objects.create(
                    consultation=consultation,
                    doctor=doctor,
                    patient=patient,
                    medications=[{
                        'name': 'Wellness Support Tablet',
                        'dosage': '1 tablet',
                        'frequency': 'Once daily',
                        'instructions': 'Take one tablet once daily after breakfast for 14 days.'
                    }],
                    instructions='Continue the recommended wellness routine and attend the scheduled follow-up.'
                )
                self.stdout.write(self.style.SUCCESS(f"Created Demo Prescription for Consultation {consultation.id}"))
            elif "Wellness Support Tablet" in str(prescription.medications):
                self.stdout.write(self.style.SUCCESS(f"Reused Demo Prescription {prescription.id}"))
            else:
                self.stdout.write(self.style.WARNING(f"Different prescription exists for Consultation {consultation.id}. Preserving it."))
                # Keep existing

            # 3. Create Daily Tasks
            tasks_data = [
                {
                    'title': 'Deep Breathing Exercise',
                    'description': 'Practice slow, controlled breathing for 5 minutes each day using the breathing technique available in MindLift.',
                    'category': 'mental',
                    'priority': 'medium',
                    'frequency': 'daily',
                }
            ]

            if mapping['patient_id'] == 8: # Shoumik
                tasks_data.append({
                    'title': 'Daily Mood Journal',
                    'description': 'Record your mood each day and briefly note any thoughts or situations that influenced how you felt.',
                    'category': 'mental',
                    'priority': 'medium',
                    'frequency': 'daily',
                })
            elif mapping['patient_id'] == 27: # Arif
                tasks_data.append({
                    'title': 'Morning Walk',
                    'description': 'Take a comfortable 20-minute morning walk and maintain a steady pace.',
                    'category': 'physical',  # using default or existing categories if applicable
                    'priority': 'medium',
                    'frequency': 'daily',
                })
            elif mapping['patient_id'] == 28: # Samir
                tasks_data.append({
                    'title': 'Digital Detox',
                    'description': 'Spend at least one hour away from phones, social media and other screens, preferably before bedtime.',
                    'category': 'lifestyle',
                    'priority': 'medium',
                    'frequency': 'daily',
                })
            elif mapping['patient_id'] == 29: # Sakib
                tasks_data.append({
                    'title': 'Meditation Practice',
                    'description': 'Practice 10–15 minutes of mindfulness meditation each day in a quiet environment.',
                    'category': 'mental',
                    'priority': 'medium',
                    'frequency': 'daily',
                })

            for task_data in tasks_data:
                # Idempotency check based on requested fields
                task = DailyTask.objects.filter(
                    doctor=doctor,
                    patient=patient,
                    title=task_data['title'],
                    start_date=today
                ).first()

                if not task:
                    DailyTask.objects.create(
                        doctor=doctor,
                        patient=patient,
                        consultation=consultation,
                        prescription=prescription,
                        title=task_data['title'],
                        description=task_data['description'],
                        category=task_data['category'],
                        priority=task_data['priority'],
                        frequency=task_data['frequency'],
                        start_date=today,
                        end_date=target_end_date,
                        duration_days=duration_days,
                        is_active=True,
                        is_completed=False
                    )
                    self.stdout.write(self.style.SUCCESS(f"Created Task '{task_data['title']}' for {patient.first_name}"))
                else:
                    # Update to intended values safely
                    task.end_date = target_end_date
                    task.duration_days = duration_days
                    task.is_active = True
                    task.description = task_data['description']
                    task.category = task_data['category']
                    task.priority = task_data['priority']
                    task.frequency = task_data['frequency']
                    task.save()
                    self.stdout.write(self.style.SUCCESS(f"Reused/Updated Task '{task_data['title']}' for {patient.first_name}"))

        self.stdout.write(self.style.SUCCESS("Demo care data seeded successfully."))
