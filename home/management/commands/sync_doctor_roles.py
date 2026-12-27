from django.core.management.base import BaseCommand
from django.db import transaction
from home.models import Doctor, User

class Command(BaseCommand):
    help = 'Safely synchronizes User.role with existing Doctor profiles'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Run the command without making any database changes',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        
        self.stdout.write(self.style.NOTICE('--- Phase 1: Analysis ---'))
        
        # Get all doctors
        all_doctors = Doctor.objects.select_related('user').all()
        total_doctors = all_doctors.count()
        
        mismatches = []
        for doctor in all_doctors:
            if doctor.user.role != 'doctor':
                mismatches.append(doctor)
                
        incorrect_roles_count = len(mismatches)
        
        self.stdout.write(f'Before:')
        self.stdout.write(f'  Doctor profiles: {total_doctors}')
        self.stdout.write(f'  Incorrect roles: {incorrect_roles_count}\n')
        
        if not mismatches:
            self.stdout.write(self.style.SUCCESS('All doctor roles are correctly synchronized.'))
            return
            
        self.stdout.write(self.style.WARNING('Found mismatches:'))
        for doctor in mismatches:
            self.stdout.write(f'  User: {doctor.user.username}')
            self.stdout.write(f'  Current role: {doctor.user.role}')
            self.stdout.write(f'  New role: doctor')
            self.stdout.write('  -')
            
        if dry_run:
            self.stdout.write(self.style.SUCCESS('\nDry-run complete. No changes were made.'))
            return
            
        # Ask for confirmation
        self.stdout.write('\n')
        confirm = input('Continue? yes/no: ')
        if confirm.lower() not in ['yes', 'y']:
            self.stdout.write(self.style.WARNING('Operation cancelled by user.'))
            return
            
        self.stdout.write(self.style.NOTICE('\n--- Phase 2: Applying Fix ---'))
        
        updated_count = 0
        skipped_count = 0
        
        with transaction.atomic():
            for doctor in mismatches:
                try:
                    user = doctor.user
                    user.role = 'doctor'
                    user.save(update_fields=['role'])
                    updated_count += 1
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f'Failed to update user {doctor.user.username}: {str(e)}'))
                    skipped_count += 1
                    
        self.stdout.write(self.style.SUCCESS('\nAfter:'))
        self.stdout.write(f'  Updated: {updated_count}')
        self.stdout.write(f'  Skipped: {skipped_count}')
        self.stdout.write(self.style.SUCCESS('Role synchronization complete.'))
