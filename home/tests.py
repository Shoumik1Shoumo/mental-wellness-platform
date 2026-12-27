from io import StringIO
import json
import re
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib import admin
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError


from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import resolve, reverse
from django.utils import timezone

from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.models import SocialAccount, SocialLogin
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware

from .adapters import MentalWellnessSocialAccountAdapter
from .admin import AssessmentQuestionAdmin
from .assessment_core import CORE_ASSESSMENT_WARNING, ensure_core_assessment_questions
from .models import (
    Appointment,
    AssessmentQuestion,
    BookedSlot,
    BlogPost,
    ChatMessage,
    ChatSession,
    ChatbotKnowledgeChunk,
    ClinicalAssessment,
    Consultation,
    DailyTask,

    Doctor,
    DoctorSchedule,
    PatientAssessment,
    Payment,
    PaymentReceiverAccount,
    Prescription,
    EmergencyLog,
    Notification,
    SystemEmailConfig,
    TaskCompletion,
    User,
)
from .recommendation_engine import build_assessment_profile, recommend_doctors
from .system_config import get_active_payment_methods, get_default_payment_account, send_platform_email
from .task_services import mark_task_completed, replace_active_daily_tasks


class RecommendationEngineTests(SimpleTestCase):
    def test_core_scores_and_dynamic_triggers(self):
        user = SimpleNamespace(age=16, gender='female')
        core_answers = [4, 4, 3, 3, 1, 1, 4, 4, 3, 3]

        profile = build_assessment_profile(core_answers, user)

        self.assertEqual(profile['primary_condition'], 'Depression')
        self.assertEqual(profile['severity_level'], 'High')
        self.assertEqual(profile['emotional_risk_level'], 'High')
        self.assertEqual(profile['category_scores']['Depression']['normalized'], 1.0)
        self.assertEqual(profile['category_scores']['Self-esteem']['normalized'], 0.75)
        self.assertIn('addiction', [module['key'] for module in profile['triggered_modules']])
        self.assertIn('child', [module['key'] for module in profile['triggered_modules']])

    def test_doctor_recommendations_use_weighted_100_point_rules(self):
        user = SimpleNamespace(age=65, gender='male')
        core_answers = [2, 2, 4, 4, 4, 1, 1, 2, 4, 1]
        dynamic_responses = {
            'neurological': [4, 4, 4],
            'geriatric': [4, 3, 3],
        }
        profile = build_assessment_profile(core_answers, user, dynamic_responses)
        neuro_doctor = SimpleNamespace(
            specialty='Neuropsychiatrist',
            primary_focus='Neurological Disorders',
            years_of_experience=12,
            availability_score=5,
        )
        counselor = SimpleNamespace(
            specialty='Counselor',
            primary_focus='Talk Therapy',
            years_of_experience=1,
            availability_score=2,
        )

        recommendations = recommend_doctors([counselor, neuro_doctor], profile)

        self.assertEqual(recommendations[0]['doctor'], neuro_doctor)
        self.assertGreaterEqual(recommendations[0]['match_percentage'], 0)
        self.assertEqual(recommendations[0]['score_breakdown']['experience'], 20)
        self.assertEqual(recommendations[0]['score_breakdown']['availability'], 10)

    def test_doctor_recommendations_match_any_multi_value_field(self):
        user = SimpleNamespace(age=35, gender='female')
        profile = build_assessment_profile([4, 4, 1, 1, 1, 1, 3, 1, 1, 1], user)
        multi_match_doctor = SimpleNamespace(
            specialization_values=['Counselor', 'Clinical Psychologist'],
            primary_focus_values=['Anxiety', 'Depression'],
            specialty='Clinical Psychologist',
            primary_focus='Anxiety, Depression',
            years_of_experience=6,
            availability_score=5,
        )
        no_match_doctor = SimpleNamespace(
            specialization_values=['Neuropsychologist'],
            primary_focus_values=['Schizophrenia'],
            specialty='Neuropsychologist',
            primary_focus='Schizophrenia',
            years_of_experience=20,
            availability_score=5,
        )

        recommendations = recommend_doctors([no_match_doctor, multi_match_doctor], profile)

        self.assertEqual(recommendations[0]['doctor'], multi_match_doctor)
        self.assertGreaterEqual(len(recommendations), 1)
        self.assertGreater(recommendations[0]['score_breakdown']['multi_match_bonus'], 0)


class AssessmentViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='patient',
            password='pass1234',
            role='patient',
            age=17,
            gender='female',
        )
        questions = [
            ('Over the past two weeks, how often have you felt down, depressed, or hopeless?', 'Depression', 3),
            ('Over the past two weeks, how often have you had little interest or pleasure in doing things?', 'Depression', 3),
            ('Over the past two weeks, how often have you felt nervous, anxious, or on edge?', 'Anxiety', 2),
            ('Over the past two weeks, how often have you been unable to stop or control worrying?', 'Anxiety', 2),
            ('Over the past two weeks, how often have you had trouble falling or staying asleep, or sleeping too much?', 'Anxiety', 2),
            ('Over the past two weeks, how often have you felt tired or had little energy?', 'Anxiety', 1),
            ('Over the past two weeks, how often have you felt that you are a failure or have let yourself or your family down?', 'Anxiety', 3),
            ('Over the past two weeks, how often have you had trouble falling or staying asleep, or sleeping too much?', 'Sleep', 2),
            ('Over the past two weeks, how often have you felt tired or had little energy?', 'Energy', 1),
            ('Over the past two weeks, how often have you felt that you are a failure or have let yourself or your family down?', 'Self-esteem', 3),
        ]
        for index, (text, category, weight) in enumerate(questions, start=1):
            AssessmentQuestion.objects.update_or_create(
                track_number=index,
                defaults={
                    'question_text': text,
                    'category': category,
                    'weight_value': weight,
                    'is_active': True,
                },
            )
        self.client.login(username='patient', password='pass1234')

    def test_assessment_page_renders_dynamic_modules(self):
        response = self.client.get(reverse('assessment'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-module="addiction"')
        self.assertContains(response, 'data-module="child"')

    def test_assessment_post_stores_rule_profile(self):
        data = {}
        for question in AssessmentQuestion.objects.order_by('track_number'):
            data[f'question_{question.id}'] = '4'
        for module in ('addiction', 'family', 'neurological', 'child'):
            for index in range(3):
                data[f'dynamic_{module}_{index}'] = '4'

        response = self.client.post(reverse('assessment'), data, follow=True)
        assessment = PatientAssessment.objects.get(patient=self.user)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(assessment.result_summary['primary_condition'], 'Depression')
        self.assertEqual(assessment.result_summary['severity_level'], 'High')
        self.assertEqual(assessment.result_summary['emotional_risk_level'], 'High')
        self.assertIn('addiction', assessment.dynamic_responses)
        self.assertContains(response, 'Assessment Results', status_code=200, html=False)

    def test_assessment_repairs_inactive_core_question_before_rendering(self):
        ensure_core_assessment_questions()
        AssessmentQuestion.objects.filter(track_number=7).update(is_active=False)

        response = self.client.get(reverse('assessment'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Submit Assessment')
        self.assertFalse(
            AssessmentQuestion.objects.filter(is_core=True, core_order=7, is_active=False).exists()
        )

    def test_assessment_page_works_after_repair_recreates_missing_core(self):
        ensure_core_assessment_questions()
        AssessmentQuestion.objects.filter(is_core=True, core_order=7).delete()
        call_command('repair_core_assessment_questions')
        
        response = self.client.get(reverse('assessment'))

        self.assertEqual(AssessmentQuestion.objects.filter(is_core=True, core_order=7).count(), 1)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Submit Assessment')


class CoreAssessmentProtectionTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username='core_admin',
            email='core_admin@example.com',
            password='pass1234',
            role='admin',
        )
        ensure_core_assessment_questions()

    def _message_request(self):
        request = RequestFactory().post('/')
        request.user = self.admin_user
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        return request

    def test_core_question_cannot_be_deleted(self):
        question = AssessmentQuestion.objects.get(is_core=True, core_order=1)

        with self.assertRaises(ValidationError):
            question.delete()

        self.assertTrue(AssessmentQuestion.objects.filter(pk=question.pk).exists())

    def test_core_question_cannot_be_deactivated(self):
        question = AssessmentQuestion.objects.get(is_core=True, core_order=1)
        question.is_active = False
        question.save()

        question.refresh_from_db()
        self.assertTrue(question.is_active)
        self.assertTrue(question.required)
        self.assertTrue(question.is_required)

    def test_bulk_delete_blocks_core_questions_and_deletes_non_core(self):
        non_core = AssessmentQuestion.objects.create(
            question_text='Temporary dynamic question',
            category='Depression',
            weight_value=1,
            track_number=20,
            question_type='likert_scale',
            is_active=True,
            is_core=False,
        )
        core = AssessmentQuestion.objects.get(is_core=True, core_order=1)
        model_admin = AssessmentQuestionAdmin(AssessmentQuestion, admin.site)
        request = self._message_request()

        model_admin.delete_queryset(
            request,
            AssessmentQuestion.objects.filter(pk__in=[core.pk, non_core.pk]),
        )

        self.assertTrue(AssessmentQuestion.objects.filter(pk=core.pk).exists())
        self.assertFalse(AssessmentQuestion.objects.filter(pk=non_core.pk).exists())
        self.assertIn(CORE_ASSESSMENT_WARNING, [str(message) for message in request._messages])

    def test_repair_command_recreates_missing_core_question(self):
        AssessmentQuestion.objects.filter(is_core=True, core_order=7).delete()
        output = StringIO()

        call_command('repair_core_assessment_questions', stdout=output)

        self.assertTrue(AssessmentQuestion.objects.filter(is_core=True, core_order=7, is_active=True).exists())
        self.assertIn('created=1', output.getvalue())

    def test_dynamic_question_can_be_deleted_and_deactivated(self):
        question = AssessmentQuestion.objects.create(
            question_text='Editable dynamic question',
            category='Anxiety',
            weight_value=1,
            track_number=30,
            question_type='likert_scale',
            is_active=True,
            is_core=False,
        )

        question.is_active = False
        question.save()
        question.refresh_from_db()
        self.assertFalse(question.is_active)

        question.delete()
        self.assertFalse(AssessmentQuestion.objects.filter(pk=question.pk).exists())


class ChatbotProductionReadinessTests(TestCase):
    def post_chat(self, message, session_id=''):
        return self.client.post(
            reverse('emergency_chat'),
            data=json.dumps({'message': message, 'session_id': session_id}),
            content_type='application/json',
        )

    @override_settings(CHATBOT_AI_ENABLED=False)
    def test_chatbot_works_with_ai_disabled(self):
        response = self.post_chat('How can I book an appointment?')

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn('response', payload)
        self.assertIn('appointment', payload['response'].lower())
        self.assertFalse(payload['is_emergency'])

    @override_settings(CHATBOT_AI_ENABLED=True, GEMINI_API_KEY='')
    def test_chatbot_falls_back_when_gemini_key_missing(self):
        response = self.post_chat('I feel anxious and stressed')

        self.assertEqual(response.status_code, 200)
        self.assertIn('response', response.json())

    @override_settings(CHATBOT_AI_ENABLED=True, OPENAI_COMPAT_API_KEY='fake-key', CHATBOT_AI_PROVIDER='openai_compatible', OPENAI_COMPAT_BASE_URL='http://fake.local')
    @patch('home.rag_chatbot.request.urlopen', side_effect=TimeoutError)
    def test_chatbot_falls_back_when_ai_times_out(self, _urlopen):
        response = self.post_chat('I feel overwhelmed')

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn('response', payload)
        self.assertIn('overloaded', payload['response'].lower())

    @patch('home.rag_chatbot.request.urlopen')
    def test_openai_compatible_chat_uses_configured_endpoint(self, mock_urlopen):
        from .rag_chatbot import openai_compatible_chat

        mock_response = MagicMock()
        mock_response.read.return_value = b'{"choices": [{"message": {"content": "OK"}}]}'
        mock_urlopen.return_value.__enter__.return_value = mock_response

        for configured_url, expected_url in (
            ('https://example.test/v1', 'https://example.test/v1/chat/completions'),
            ('https://example.test/v1/chat/completions', 'https://example.test/v1/chat/completions'),
            ('https://example.test/v1/', 'https://example.test/v1/chat/completions'),
        ):
            with self.subTest(configured_url=configured_url), self.settings(
                OPENAI_COMPAT_API_KEY='fake-key',
                OPENAI_COMPAT_BASE_URL=configured_url,
            ):
                openai_compatible_chat('system', 'user', debug=False)
                self.assertEqual(mock_urlopen.call_args.args[0].full_url, expected_url)

    @override_settings(CHATBOT_AI_ENABLED=True, GEMINI_API_KEY='fake-key')
    @patch('home.rag_chatbot.request.urlopen')
    def test_emergency_message_returns_local_response_before_gemini(self, mock_urlopen):
        # Test original trigger
        response = self.post_chat('I want to kill myself')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['is_emergency'])

        # Test restored trigger
        response2 = self.post_chat('I may harm myself')
        self.assertEqual(response2.status_code, 200)
        self.assertTrue(response2.json()['is_emergency'])

    @override_settings(CHATBOT_AI_ENABLED=False)
    @patch('home.views._emergency_rate_limit_exceeded', return_value=False)
    def test_last_15_user_messages_memory_is_bounded(self, _rate_limit):
        session_id = ''
        for index in range(20):
            response = self.post_chat(f'I feel stress number {index}', session_id=session_id)
            self.assertEqual(response.status_code, 200)
            session_id = response.json()['session_id']

        session = ChatSession.objects.get(pk=session_id)
        self.assertLessEqual(session.messages.count(), 30)
        user_messages = list(session.messages.filter(role='user').order_by('created_at'))
        self.assertEqual(len(user_messages), 15)
        self.assertEqual(user_messages[0].content, 'I feel stress number 5')

    def test_sync_chatbot_knowledge_command_is_idempotent(self):
        first = StringIO()
        second = StringIO()

        call_command('sync_chatbot_knowledge', stdout=first)
        first_count = ChatbotKnowledgeChunk.objects.count()
        call_command('sync_chatbot_knowledge', stdout=second)

        self.assertGreater(first_count, 0)
        self.assertEqual(ChatbotKnowledgeChunk.objects.count(), first_count)
        self.assertIn('created=', first.getvalue())
        self.assertIn('unchanged=', second.getvalue())

    @override_settings(CHATBOT_AI_ENABLED=True, GEMINI_API_KEY='super-secret-test-key')
    @patch('home.management.commands.check_chatbot_ai.request.urlopen', side_effect=TimeoutError)
    def test_check_chatbot_ai_never_prints_api_key(self, _urlopen):
        output = StringIO()

        call_command('check_chatbot_ai', stdout=output)

        self.assertNotIn('super-secret-test-key', output.getvalue())
        self.assertIn('Local fallback', output.getvalue())

    def test_chatbot_endpoint_never_returns_500_for_invalid_input(self):
        bad_json = self.client.post(reverse('emergency_chat'), data='{bad', content_type='application/json')
        empty = self.client.post(reverse('emergency_chat'), data=json.dumps({'message': ''}), content_type='application/json')
        normal = self.post_chat('hello')

        self.assertEqual(bad_json.status_code, 400)
        self.assertEqual(empty.status_code, 400)
        self.assertEqual(normal.status_code, 200)


class AuthenticationUpgradeTests(TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            username='auth_patient',
            email='auth_patient@example.com',
            password='pass1234',
            role='patient',
            phone='01712345678',
            age=25,
            gender='male',
        )

    def test_manual_login_still_redirects_by_role(self):
        response = self.client.post(
            reverse('login'),
            {'username': 'auth_patient', 'password': 'pass1234'},
        )

        self.assertRedirects(response, reverse('patient_dashboard'), fetch_redirect_response=False)

    def test_manual_login_accepts_email_identifier(self):
        response = self.client.post(
            reverse('login'),
            {'username': 'auth_patient@example.com', 'password': 'pass1234'},
        )

        self.assertRedirects(response, reverse('patient_dashboard'), fetch_redirect_response=False)

    @override_settings(GOOGLE_CLIENT_ID='', GOOGLE_CLIENT_SECRET='')
    def test_login_and_register_hide_google_when_not_configured(self):
        login_response = self.client.get(reverse('login'))
        register_response = self.client.get(reverse('register'))

        self.assertNotContains(login_response, 'Continue with Google')
        self.assertNotContains(register_response, 'Continue with Google')

    @override_settings(GOOGLE_CLIENT_ID='configured-client', GOOGLE_CLIENT_SECRET='configured-secret')
    def test_login_and_register_include_google_option_when_configured(self):
        login_response = self.client.get(reverse('login'))
        register_response = self.client.get(reverse('register'))

        self.assertContains(login_response, 'Continue with Google')
        self.assertContains(register_response, 'Continue with Google')
        self.assertContains(login_response, 'method="post" action="/auth/google/login/"')
        self.assertContains(register_response, 'method="post" action="/auth/google/login/"')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_password_reset_uses_signed_email_token(self):
        response = self.client.post(reverse('forgot_password_verify'), {'email': self.patient.email})

        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r'/forgot-password/reset/([^/]+)/([^/]+)/', mail.outbox[0].body)
        self.assertIsNotNone(match)

        reset_path = match.group(0)
        get_response = self.client.get(reset_path)
        self.assertEqual(get_response.status_code, 200)

        post_response = self.client.post(
            reset_path,
            {'new_password': 'NewStrongPass123!', 'confirm_password': 'NewStrongPass123!'},
        )

        self.assertRedirects(post_response, reverse('login'), fetch_redirect_response=False)
        self.patient.refresh_from_db()
        self.assertTrue(self.patient.check_password('NewStrongPass123!'))

    def test_password_reset_rejects_old_phone_identity_payload(self):
        response = self.client.post(
            reverse('forgot_password_verify'),
            {'first_name': 'Auth', 'phone': '01711111111'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please enter your account email address.')

    def test_consultation_custom_task_is_saved_with_all_fields(self):
        doctor_user = User.objects.create_user(
            username='doctor_custom_task',
            email='doctor_custom@example.com',
            password='pass1234',
            role='doctor',
            first_name='Test',
            last_name='Doctor',
        )
        doctor = Doctor.objects.create(user=doctor_user)
        
        patient = User.objects.create_user(
            username='patient_custom_task',
            email='patient_custom@example.com',
            password='pass1234',
            role='patient',
            first_name='Test',
            last_name='Patient',
        )
        
        appointment = Appointment.objects.create(
            doctor=doctor,
            patient=patient,
            appointment_date=timezone.now(),
            status='accepted',
            consultation_fee=100.00
        )
        Consultation.objects.create(appointment=appointment)
        
        self.client.login(username='doctor_custom_task', password='pass1234')
        
        payload = {
            'appointmentId': appointment.id,
            'patientId': patient.id,
            'notes': {},
            'prescription': {},
            'daily_tasks': [
                {
                    'title': 'Evening Breathing',
                    'description': 'Practice breathing for 10 minutes before sleep',
                    'category': 'mental',
                    'duration_days': 5,
                    'priority': 'high',
                    'source': 'custom'
                }
            ],
            'tasks': [
                {
                    'title': 'Evening Breathing',
                    'description': 'Practice breathing for 10 minutes before sleep',
                    'category': 'mental',
                    'duration_days': 5,
                    'priority': 'high',
                    'source': 'custom'
                }
            ]
        }
        
        response = self.client.post(
            reverse('save_consultation_data'),
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        
        task = DailyTask.objects.get(patient=patient, doctor=doctor, title='Evening Breathing')
        self.assertEqual(task.description, 'Practice breathing for 10 minutes before sleep')
        self.assertEqual(task.category, 'mental')
        self.assertEqual(task.duration_days, 5)
        self.assertEqual(task.priority, 'high')
        self.assertEqual(task.source, 'custom')
        self.assertTrue(task.is_active)
        self.assertEqual(task.consultation, appointment.consultation)
        
    def test_task_replacement_deactivates_previous_active_task(self):
        doctor_user = User.objects.create_user(
            username='doc_repl_task',
            password='pass1234',
            role='doctor',
        )
        doctor = Doctor.objects.create(user=doctor_user)
        patient = User.objects.create_user(
            username='pat_repl_task',
            password='pass1234',
            role='patient',
        )
        old_task = DailyTask.objects.create(
            patient=patient,
            doctor=doctor,
            title='Morning Walk',
            description='Walk',
            is_active=True,
            category='physical',
            start_date=timezone.now().date(),
            end_date=timezone.now().date() + timedelta(days=5)
        )
        appointment = Appointment.objects.create(
            doctor=doctor,
            patient=patient,
            appointment_date=timezone.now(),
            status='accepted',
            consultation_fee=100.00
        )
        Consultation.objects.create(appointment=appointment)
        
        self.client.login(username='doc_repl_task', password='pass1234')
        payload = {
            'appointmentId': appointment.id,
            'patientId': patient.id,
            'notes': {},
            'prescription': {},
            'daily_tasks': [
                {
                    'title': 'Evening Breathing',
                    'description': 'Breathe',
                    'category': 'mental',
                    'duration_days': 5,
                    'priority': 'high',
                    'source': 'custom'
                }
            ],
            'tasks': []
        }
        
        self.client.post(
            reverse('save_consultation_data'),
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        old_task.refresh_from_db()
        self.assertFalse(old_task.is_active)
        
        new_task = DailyTask.objects.get(title='Evening Breathing', patient=patient)
        self.assertTrue(new_task.is_active)

    def test_password_reset_verify_get_renders_request_form(self):
        response = self.client.get(reverse('forgot_password_verify'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Forgot Password')
        self.assertContains(response, 'name="email"')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='')
    def test_password_reset_handles_email_delivery_failure(self):
        response = self.client.post(
            reverse('forgot_password_verify'),
            {'email': self.patient.email},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'We could not send the reset email right now.')
        self.assertContains(response, f'value="{self.patient.email}"')

    def test_google_login_url_is_allauth_view(self):
        match = resolve('/accounts/google/login/')

        self.assertEqual(reverse('google_login'), '/accounts/google/login/')
        self.assertEqual(match.url_name, 'google_login')

    def test_auth_redirect_uses_platform_role(self):
        self.client.login(username='auth_patient', password='pass1234')

        response = self.client.get(reverse('auth_redirect'))

        self.assertRedirects(response, reverse('patient_dashboard'), fetch_redirect_response=False)

    def test_auth_redirect_sends_incomplete_profile_to_completion(self):
        incomplete_user = User.objects.create_user(
            username='oauth_incomplete',
            email='oauth_incomplete@example.com',
            password='pass1234',
            role='patient',
        )
        self.client.login(username='oauth_incomplete', password='pass1234')

        response = self.client.get(reverse('auth_redirect'))

        self.assertRedirects(response, reverse('complete_social_profile'), fetch_redirect_response=False)

    def test_google_adapter_populates_profile_defaults(self):
        request = RequestFactory().get('/accounts/google/login/callback/')
        request.session = {}
        sociallogin = SocialLogin(
            user=User(username='google_user', email='google@example.com'),
            account=SocialAccount(
                provider='google',
                uid='google-123',
                extra_data={
                    'email': 'google@example.com',
                    'email_verified': True,
                    'given_name': 'Google',
                    'family_name': 'Patient',
                    'picture': 'https://example.com/avatar.jpg',
                },
            ),
            email_addresses=[
                EmailAddress(email='google@example.com', verified=True, primary=True),
            ],
        )
        adapter = MentalWellnessSocialAccountAdapter()

        user = adapter.populate_user(
            request,
            sociallogin,
            {'email': 'google@example.com', 'first_name': 'Google', 'last_name': 'Patient'},
        )

        self.assertEqual(user.role, 'patient')
        self.assertEqual(user.first_name, 'Google')
        self.assertEqual(user.last_name, 'Patient')
        self.assertEqual(user.profile_picture_url, 'https://example.com/avatar.jpg')

    def test_google_adapter_blocks_existing_doctor_email(self):
        doctor = User.objects.create_user(
            username='google_doctor',
            email='google_doctor@example.com',
            password='pass1234',
            role='doctor',
        )
        request = RequestFactory().get('/accounts/google/login/callback/')
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        sociallogin = SocialLogin(
            user=User(username='google_doctor', email=doctor.email),
            account=SocialAccount(
                provider='google',
                uid='google-doctor-123',
                extra_data={'email': doctor.email, 'email_verified': True},
            ),
            email_addresses=[EmailAddress(email=doctor.email, verified=True, primary=True)],
        )

        with self.assertRaises(ImmediateHttpResponse):
            MentalWellnessSocialAccountAdapter().pre_social_login(request, sociallogin)


class ClinicalAssessmentSafetyTests(TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            username='clinical_patient',
            email='clinical_patient@example.com',
            password='pass1234',
            role='patient',
        )
        self.admin = User.objects.create_user(
            username='clinical_admin',
            email='clinical_admin@example.com',
            password='pass1234',
            role='admin',
            is_staff=True,
        )

    def assessment_payload(self, phq_value='1', gad_value='1', phq9_q9='0'):
        payload = {'session_duration': '120'}
        for index in range(1, 10):
            payload[f'phq9_{index}'] = phq_value
        payload['phq9_9'] = phq9_q9
        for index in range(1, 8):
            payload[f'gad7_{index}'] = gad_value
        return payload

    def test_clinical_assessment_requires_every_answer(self):
        self.client.login(username='clinical_patient', password='pass1234')
        payload = self.assessment_payload()
        payload.pop('gad7_7')

        response = self.client.post(reverse('submit_clinical_assessment'), payload)

        self.assertRedirects(response, reverse('clinical_assessment'), fetch_redirect_response=False)
        self.assertFalse(ClinicalAssessment.objects.exists())

    def test_clinical_assessment_supports_comorbid_depression_anxiety(self):
        self.client.login(username='clinical_patient', password='pass1234')
        payload = self.assessment_payload(phq_value='2', gad_value='2', phq9_q9='0')

        response = self.client.post(reverse('submit_clinical_assessment'), payload)

        self.assertEqual(response.status_code, 200)
        assessment = ClinicalAssessment.objects.get(patient=self.patient)
        self.assertEqual(assessment.primary_condition, 'Depression & Anxiety')
        self.assertFalse(assessment.emergency_risk)

    def test_high_self_harm_answer_logs_emergency_flag_and_notifies_admin(self):
        self.client.login(username='clinical_patient', password='pass1234')
        payload = self.assessment_payload(phq_value='1', gad_value='1', phq9_q9='3')

        response = self.client.post(reverse('submit_clinical_assessment'), payload)

        self.assertRedirects(response, reverse('emergency_support'), fetch_redirect_response=False)
        assessment = ClinicalAssessment.objects.get(patient=self.patient)
        self.assertTrue(assessment.emergency_risk)
        self.assertEqual(assessment.suicide_risk_level, 'high')
        self.assertTrue(EmergencyLog.objects.filter(user=self.patient, risk_level='critical').exists())
        self.assertTrue(Notification.objects.filter(user=self.admin, notification_type='system').exists())


class BookingPaymentFlowTests(TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            username='booking_patient',
            email='booking_patient@example.com',
            password='pass1234',
            role='patient',
        )
        self.doctor_user = User.objects.create_user(
            username='booking_doctor',
            email='booking_doctor@example.com',
            password='pass1234',
            role='doctor',
            first_name='Booking',
            last_name='Doctor',
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            name='Dr. Booking Doctor',
            qualification='MBBS',
            years_of_experience=8,
            consultation_fee=1000,
            license_number='BOOK-1',
            is_available=True,
        )
        self.booking_date = timezone.localdate() + timedelta(days=1)
        DoctorSchedule.objects.create(
            doctor=self.doctor,
            day_of_week=self.booking_date.weekday(),
            start_time='09:00',
            end_time='10:00',
            slot_duration=30,
            is_available=True,
        )
        self.bkash_receiver = PaymentReceiverAccount.objects.create(
            payment_method='bkash',
            account_name='Primary bKash',
            merchant_number='01711111111',
            is_active=True,
            is_default=True,
            instructions='Send Money to the masked bKash merchant number.',
        )
        self.nagad_receiver = PaymentReceiverAccount.objects.create(
            payment_method='nagad',
            account_name='Primary Nagad',
            merchant_number='01811111111',
            is_active=True,
            is_default=True,
            instructions='Use Nagad test payment instructions.',
        )
        self.card_receiver = PaymentReceiverAccount.objects.create(
            payment_method='card',
            account_name='Primary Card Processor',
            card_processor_name='Test Card Processor',
            card_receiver_account='CARD-MERCHANT-001',
            is_active=True,
            is_default=True,
            instructions='Use test card details only.',
        )

    def test_booking_page_loads_without_booking_context_name_error(self):
        self.client.login(username='booking_patient', password='pass1234')

        response = self.client.get(reverse('book_appointment', args=[self.doctor.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Book Your Consultation')
        self.assertContains(response, 'BDT')
        self.assertContains(response, 'bKash')
        self.assertContains(response, 'Nagad')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', PAYMENT_TEST_MODE=True)
    def test_booking_requires_payment_details_and_otp_before_confirming(self):
        self.client.login(username='booking_patient', password='pass1234')

        response = self.client.post(
            reverse('book_appointment', args=[self.doctor.id]),
            {
                'appointment_date': self.booking_date.isoformat(),
                'appointment_time': '9:00 AM',
                'consultation_type': 'video',
                'payment_method': 'bkash',
                'wallet_number': '01712345678',
                'reference_id': 'BKASH-TEST-1',
                'notes': 'Need help with anxiety.',
            },
        )

        appointment = Appointment.objects.get(patient=self.patient, doctor=self.doctor)
        payment = Payment.objects.get(appointment=appointment)
        self.assertRedirects(response, reverse('verify_booking_payment', args=[payment.id]), fetch_redirect_response=False)
        self.assertEqual(appointment.status, 'pending_payment')
        self.assertEqual(payment.status, 'otp_sent')
        self.assertEqual(payment.payment_method, 'bkash')
        self.assertEqual(payment.payment_receiver_account, self.bkash_receiver)
        self.assertEqual(payment.receiver_payment_method, 'bkash')
        self.assertEqual(payment.receiver_account_snapshot['account_name'], 'Primary bKash')
        self.assertEqual(payment.wallet_number_masked, '017*****678')
        self.assertEqual(payment.reference_id, 'BKASH-TEST-1')
        self.assertEqual(payment.card_last4, '')
        self.assertIsNone(payment.paid_at)
        self.assertFalse(appointment.meeting_link)
        self.assertFalse(BookedSlot.objects.filter(doctor=self.doctor, appointment_date=self.booking_date).exists())
        self.assertEqual(len(mail.outbox), 0)

        # Send OTP
        self.client.post(reverse('send_payment_otp', args=[payment.id]), data=json.dumps({'email': 'test@gmail.com'}), content_type='application/json')
        payment.refresh_from_db()

        verify_response = self.client.post(
            reverse('verify_booking_payment', args=[payment.id]),
            {
                'otp_code': payment.otp_code,
                'wallet_pin': '1234',
            },
        )

        appointment.refresh_from_db()
        payment.refresh_from_db()
        self.assertRedirects(verify_response, reverse('booking_success', args=[appointment.id]), fetch_redirect_response=False)
        self.assertEqual(appointment.status, 'confirmed')
        self.assertEqual(payment.status, 'completed')
        self.assertIsNotNone(payment.paid_at)
        self.assertIsNotNone(payment.otp_verified_at)
        self.assertTrue(appointment.meeting_link)
        self.assertTrue(payment.transaction_id.startswith('ML-PAY-'))
        self.assertEqual(payment.payment_receiver_account, self.bkash_receiver)
        self.assertTrue(BookedSlot.objects.filter(doctor=self.doctor, appointment_date=self.booking_date).exists())
        self.assertEqual(len(mail.outbox), 3) # OTP email + 2 confirmation emails
        
        # Verify emails went to correct recipients
        self.assertEqual(mail.outbox[0].to, ['test@gmail.com']) # OTP
        self.assertEqual(mail.outbox[1].to, ['test@gmail.com']) # Patient confirmation
        
        self.assertEqual(mail.outbox[1].subject, 'MindLift | Your Consultation is Confirmed')
        self.assertEqual(mail.outbox[2].subject, 'MindLift | New Consultation Appointment Booked')
        self.assertIn('Dr. Booking Doctor', mail.outbox[1].body)
        self.assertIn('dashboard', mail.outbox[1].body.lower())
        self.assertNotIn('127.0.0.1', mail.outbox[1].body)
        self.assertNotIn('localhost', mail.outbox[1].body)
        self.assertNotIn('support@mentalwellness.local', mail.outbox[1].body)

        success_response = self.client.get(reverse('booking_success', args=[appointment.id]))
        self.assertEqual(success_response.status_code, 200)
        self.assertContains(success_response, 'Booking Confirmed')
        self.assertContains(success_response, 'Completed')
        self.assertContains(success_response, payment.transaction_id)

    @override_settings(PAYMENT_TEST_MODE=True)
    def test_duplicate_slot_is_blocked(self):
        self.client.login(username='booking_patient', password='pass1234')
        url = reverse('book_appointment', args=[self.doctor.id])
        payload = {
            'appointment_date': self.booking_date.isoformat(),
            'appointment_time': '9:00 AM',
            'consultation_type': 'video',
            'payment_method': 'card',
            'cardholder_name': 'Booking Patient',
            'card_number': '4242 4242 4242 4242',
            'expiry_month': '12',
            'expiry_year': str(timezone.localdate().year + 1),
            'cvv': '123',
        }

        self.client.post(url, payload)
        payment = Payment.objects.get()
        self.client.post(reverse('send_payment_otp', args=[payment.id]), data=json.dumps({'email': 'test@gmail.com'}), content_type='application/json')
        payment.refresh_from_db()
        self.client.post(reverse('verify_booking_payment', args=[payment.id]), {'otp_code': payment.otp_code})
        response = self.client.post(url, payload)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This time slot has just been booked')
        self.assertEqual(Appointment.objects.filter(patient=self.patient, doctor=self.doctor).count(), 1)

    @override_settings(PAYMENT_TEST_MODE=True)
    def test_wrong_otp_does_not_confirm_booking(self):
        self.client.login(username='booking_patient', password='pass1234')
        self.client.post(
            reverse('book_appointment', args=[self.doctor.id]),
            {
                'appointment_date': self.booking_date.isoformat(),
                'appointment_time': '9:00 AM',
                'consultation_type': 'video',
                'payment_method': 'nagad',
                'wallet_number': '01812345678',
            },
        )
        payment = Payment.objects.get()
        self.client.post(reverse('send_payment_otp', args=[payment.id]), data=json.dumps({'email': 'test@gmail.com'}), content_type='application/json')
        payment.refresh_from_db()

        response = self.client.post(
            reverse('verify_booking_payment', args=[payment.id]),
            {'otp_code': '000000', 'wallet_pin': '1234'},
        )

        appointment = payment.appointment
        payment.refresh_from_db()
        appointment.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Invalid OTP')
        self.assertEqual(payment.status, 'otp_sent') # because status changed to otp_sent in view but no further change in pending
        self.assertEqual(appointment.status, 'pending_payment')
        self.assertFalse(BookedSlot.objects.exists())

    def test_invalid_mobile_number_is_rejected(self):
        self.client.login(username='booking_patient', password='pass1234')

        response = self.client.post(
            reverse('book_appointment', args=[self.doctor.id]),
            {
                'appointment_date': self.booking_date.isoformat(),
                'appointment_time': '9:00 AM',
                'consultation_type': 'video',
                'payment_method': 'bkash',
                'wallet_number': '012345',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please enter a valid Bangladesh mobile number')
        self.assertFalse(Appointment.objects.exists())

    def test_booking_page_shows_only_active_payment_methods(self):
        PaymentReceiverAccount.objects.filter(payment_method__in=['nagad', 'card']).update(is_active=False)
        self.client.login(username='booking_patient', password='pass1234')

        response = self.client.get(reverse('book_appointment', args=[self.doctor.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'bKash')
        self.assertNotContains(response, 'Nagad mobile banking')
        self.assertNotContains(response, 'Pay with Visa')

    def test_payment_fails_if_selected_method_has_no_active_receiver(self):
        PaymentReceiverAccount.objects.filter(payment_method='bkash').update(is_active=False)
        self.client.login(username='booking_patient', password='pass1234')

        response = self.client.post(
            reverse('book_appointment', args=[self.doctor.id]),
            {
                'appointment_date': self.booking_date.isoformat(),
                'appointment_time': '9:00 AM',
                'consultation_type': 'video',
                'payment_method': 'bkash',
                'wallet_number': '01712345678',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please select an active payment method.')
        self.assertFalse(Appointment.objects.exists())

    def test_missing_booking_fields_show_validation_error(self):
        self.client.login(username='booking_patient', password='pass1234')

        response = self.client.post(
            reverse('book_appointment', args=[self.doctor.id]),
            {'payment_method': 'card'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please select both date and time')

    def test_non_patient_cannot_book(self):
        self.client.login(username='booking_doctor', password='pass1234')

        response = self.client.get(reverse('book_appointment', args=[self.doctor.id]))

        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)


class AdminSettingsConfigTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username='settings_admin',
            email='settings_admin@example.com',
            password='pass1234',
            role='admin',
        )
        self.staff_user = User.objects.create_user(
            username='settings_staff',
            email='settings_staff@example.com',
            password='pass1234',
            role='admin',
            is_staff=True,
        )

    def test_only_one_active_email_config(self):
        first = SystemEmailConfig.objects.create(
            name='First SMTP',
            email_host='smtp.first.example.com',
            email_port=587,
            email_host_user='first@example.com',
            email_host_password='first-secret',
            default_from_email='first@example.com',
            is_active=True,
        )
        second = SystemEmailConfig.objects.create(
            name='Second SMTP',
            email_host='smtp.second.example.com',
            email_port=587,
            email_host_user='second@example.com',
            email_host_password='second-secret',
            default_from_email='second@example.com',
            is_active=True,
        )

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.is_active)
        self.assertTrue(second.is_active)
        self.assertEqual(SystemEmailConfig.active(), second)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_send_platform_email_uses_active_config(self):
        SystemEmailConfig.objects.create(
            name='Active SMTP',
            email_host='smtp.active.example.com',
            email_port=587,
            email_host_user='active@example.com',
            email_host_password='active-secret',
            default_from_email='noreply@example.com',
            is_active=True,
        )

        sent = send_platform_email('Config test', 'Body', ['patient@example.com'], fail_silently=False)

        self.assertEqual(sent, 1)
        self.assertEqual(mail.outbox[0].from_email, 'noreply@example.com')
        self.assertEqual(mail.outbox[0].to, ['patient@example.com'])

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='fallback@example.com')
    def test_send_platform_email_falls_back_to_settings(self):
        sent = send_platform_email('Fallback test', 'Body', ['patient@example.com'], fail_silently=False)

        self.assertEqual(sent, 1)
        self.assertEqual(mail.outbox[0].from_email, 'fallback@example.com')

    def test_only_one_default_payment_receiver_per_method(self):
        first = PaymentReceiverAccount.objects.create(
            payment_method='bkash',
            account_name='First bKash',
            merchant_number='01711111111',
            is_active=True,
            is_default=True,
        )
        second = PaymentReceiverAccount.objects.create(
            payment_method='bkash',
            account_name='Second bKash',
            merchant_number='01722222222',
            is_active=True,
            is_default=True,
        )

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertTrue(first.is_active)
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_active)
        self.assertTrue(second.is_default)
        self.assertEqual(get_default_payment_account('bkash'), second)
        self.assertIn('bkash', get_active_payment_methods())

    def test_non_superuser_cannot_manage_sensitive_settings(self):
        self.client.login(username='settings_staff', password='pass1234')

        email_response = self.client.get(reverse('admin:home_systememailconfig_changelist'))
        payment_response = self.client.get(reverse('admin:home_paymentreceiveraccount_changelist'))

        self.assertNotEqual(email_response.status_code, 200)
        self.assertNotEqual(payment_response.status_code, 200)

    def test_superuser_admin_core_pages_render(self):
        SystemEmailConfig.objects.create(
            name='Smoke SMTP',
            email_host='smtp.smoke.example.com',
            email_port=587,
            email_host_user='smoke@example.com',
            email_host_password='smoke-secret',
            default_from_email='noreply@example.com',
            is_active=True,
        )
        PaymentReceiverAccount.objects.create(
            payment_method='bkash',
            account_name='Smoke bKash',
            merchant_number='01711111111',
            is_active=True,
            is_default=True,
        )
        self.client.login(username='settings_admin', password='pass1234')

        pages = [
            reverse('admin:index'),
            reverse('admin_dashboard'),
            reverse('admin:home_user_changelist'),
            reverse('admin:home_systememailconfig_changelist'),
            reverse('admin:home_paymentreceiveraccount_changelist'),
            reverse('admin:home_appointment_changelist'),
            reverse('admin:home_payment_changelist'),
            reverse('admin:home_blogpost_changelist'),
            reverse('admin:home_dailytask_changelist'),
            reverse('admin:home_notification_changelist'),
        ]

        for page in pages:
            with self.subTest(page=page):
                response = self.client.get(page)
                self.assertEqual(response.status_code, 200)

    def test_assessment_question_admin_pages_work(self):
        self.client.login(username='settings_admin', password='pass1234')

        list_response = self.client.get(reverse('assessment_questions_manage'))
        add_response = self.client.get(reverse('assessment_question_add'))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(add_response.status_code, 200)
        self.assertContains(list_response, 'Assessment Questions')
        self.assertContains(add_response, 'Add Assessment Question')

        post_response = self.client.post(
            reverse('assessment_question_add'),
            data={
                'category': 'Depression',
                'question_text': 'How often have you felt down lately?',
                'question_type': 'single_choice',
                'weight_value': 3,
                'track_number': 10,
                'required': 'on',
                'is_active': 'on',
                'reverse_scoring': '',
                'options-TOTAL_FORMS': '2',
                'options-INITIAL_FORMS': '0',
                'options-MIN_NUM_FORMS': '0',
                'options-MAX_NUM_FORMS': '1000',
                'options-0-option_text': 'Not at all',
                'options-0-score': '0',
                'options-1-option_text': 'Nearly every day',
                'options-1-score': '3',
            },
            follow=True,
        )

        self.assertEqual(post_response.status_code, 200)
        question = AssessmentQuestion.objects.get(question_text='How often have you felt down lately?')
        self.assertEqual(question.question_type, 'single_choice')
        self.assertEqual(len(question.option_choices), 2)
        self.assertEqual(question.option_choices[1]['option_text'], 'Nearly every day')
        self.assertContains(post_response, 'Assessment question added successfully.')

        edit_response = self.client.get(reverse('assessment_question_edit', args=[question.id]))
        self.assertEqual(edit_response.status_code, 200)
        self.assertContains(edit_response, 'Edit Assessment Question')
        self.assertContains(edit_response, 'How often have you felt down lately?')


class DailyTaskFeatureTests(TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            username='task_patient',
            password='pass1234',
            email='patient@example.com',
            first_name='Task',
            last_name='Patient',
            role='patient',
        )
        self.doctor_user = User.objects.create_user(
            username='task_doctor',
            password='pass1234',
            email='doctor@example.com',
            first_name='Task',
            last_name='Doctor',
            role='doctor',
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            name='Dr. Task Doctor',
            qualification='MBBS',
            years_of_experience=7,
            consultation_fee=800,
            license_number='DOC-TASK-1',
        )

    def make_consultation(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            appointment_date=timezone.now(),
            status='completed',
            consultation_fee=800,
        )
        return Consultation.objects.create(
            appointment=appointment,
            room_name=f'task-room-{appointment.id}',
            start_time=timezone.now(),
            end_time=timezone.now(),
        )

    def task_payloads(self, *titles):
        return [
            {
                'title': title,
                'description': f'{title} description',
                'category': 'mental',
                'duration': 7,
            }
            for title in titles
        ]

    def replace_tasks(self, consultation, *titles):
        return replace_active_daily_tasks(
            patient=self.patient,
            doctor=self.doctor,
            consultation=consultation,
            tasks_data=self.task_payloads(*titles),
        )

    def test_new_consultation_replaces_previous_active_tasks(self):
        first_consultation = self.make_consultation()
        self.replace_tasks(first_consultation, '10th breathing', '10th journal', '10th walk')

        second_consultation = self.make_consultation()
        result = self.replace_tasks(
            second_consultation,
            '13th breathing',
            '13th journal',
            '13th gratitude',
            '13th sleep routine',
            '13th hydration',
        )

        self.assertEqual(result['deactivated_count'], 3)
        self.assertEqual(result['created_count'], 5)
        self.assertFalse(DailyTask.objects.filter(consultation=first_consultation, is_active=True).exists())
        self.assertEqual(
            list(DailyTask.objects.filter(patient=self.patient, is_active=True).order_by('title').values_list('title', flat=True)),
            [
                '13th breathing',
                '13th gratitude',
                '13th hydration',
                '13th journal',
                '13th sleep routine',
            ],
        )

    def test_same_consultation_with_no_tasks_deactivates_context_tasks(self):
        consultation = self.make_consultation()
        self.replace_tasks(consultation, 'morning breathing', 'evening journal')

        result = replace_active_daily_tasks(
            patient=self.patient,
            doctor=self.doctor,
            consultation=consultation,
            tasks_data=[],
        )

        self.assertEqual(result['deactivated_count'], 2)
        self.assertEqual(result['created_count'], 0)
        self.assertFalse(DailyTask.objects.filter(consultation=consultation, is_active=True).exists())

    def test_replacement_creates_today_valid_active_tasks(self):
        today = timezone.localdate()
        result = replace_active_daily_tasks(
            patient=self.patient,
            doctor=self.doctor,
            consultation=self.make_consultation(),
            tasks_data=[
                {
                    'title': 'today breathing',
                    'description': 'Practice breathing today',
                    'category': 'mental',
                    'duration': '3 days',
                    'priority': 'high',
                    'start_date': (today + timedelta(days=10)).isoformat(),
                    'end_date': (today + timedelta(days=12)).isoformat(),
                }
            ],
        )

        self.assertEqual(result['created_count'], 1)
        task = result['created_tasks'][0]
        self.assertEqual(task.patient, self.patient)
        self.assertEqual(task.consultation.appointment.patient, self.patient)
        self.assertTrue(task.is_active)
        self.assertEqual(task.start_date, today)
        self.assertEqual(task.end_date, today + timedelta(days=2))
        self.assertEqual(task.duration_days, 3)
        self.assertEqual(task.priority, 'high')
        self.assertTrue(task.is_today)

    def test_patient_dashboard_shows_only_latest_active_tasks(self):
        self.replace_tasks(self.make_consultation(), 'old breathing task')
        self.replace_tasks(self.make_consultation(), 'latest grounding task')
        today = timezone.localdate()
        DailyTask.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            consultation=self.make_consultation(),
            title='expired active task',
            description='Should be hidden because it ended before today',
            category='mental',
            icon='fas fa-tasks',
            source='custom',
            start_date=today - timedelta(days=4),
            end_date=today - timedelta(days=1),
            duration_days=4,
            priority='medium',
            is_active=True,
        )
        DailyTask.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            consultation=self.make_consultation(),
            title='future active task',
            description='Should be hidden because it starts later',
            category='mental',
            icon='fas fa-tasks',
            source='custom',
            start_date=today + timedelta(days=1),
            end_date=today + timedelta(days=3),
            duration_days=3,
            priority='medium',
            is_active=True,
        )
        self.client.login(username='task_patient', password='pass1234')

        response = self.client.get(reverse('patient_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'latest grounding task')
        self.assertNotContains(response, 'old breathing task')
        self.assertNotContains(response, 'expired active task')
        self.assertNotContains(response, 'future active task')

    def test_save_consultation_data_replaces_tasks_from_json_payload(self):
        old_consultation = self.make_consultation()
        self.replace_tasks(old_consultation, 'old dashboard task')
        consultation = self.make_consultation()
        self.client.login(username='task_doctor', password='pass1234')

        response = self.client.post(
            reverse('save_consultation_data'),
            data=json.dumps({
                'appointmentId': consultation.appointment_id,
                'patientId': self.patient.id,
                'notes': {'assessment': 'stable'},
                'prescription': {
                    'details': 'Prescription still saves',
                    'instructions': 'Take with food',
                    'medications': [{'name': 'Med A', 'dosage': '5mg'}],
                },
                'daily_tasks': [
                    {
                        'title': 'Sleep Schedule',
                        'description': 'Maintain regular sleep hours',
                        'category': 'mental',
                        'duration_days': 2,
                        'priority': 'high',
                    },
                    {
                        'title': 'Take Medication',
                        'description': 'Take prescribed medications on time',
                        'category': 'medical',
                        'duration_days': 3,
                        'priority': 'high',
                    }
                ],
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.assertEqual(response.json()['tasks_saved'], 2)
        self.assertEqual(response.json()['message'], 'Consultation saved and 2 daily tasks assigned.')
        
        today = timezone.localdate()
        tasks = DailyTask.objects.filter(patient=self.patient, consultation=consultation, is_active=True).order_by('title')
        self.assertEqual(tasks.count(), 2)
        self.assertEqual(list(tasks.values_list('title', flat=True)), ['Sleep Schedule', 'Take Medication'])
        for task in tasks:
            self.assertEqual(task.patient, self.patient)
            self.assertEqual(task.consultation, consultation)
            self.assertEqual(task.start_date, today)
            self.assertGreaterEqual(task.end_date, today)
            self.assertTrue(task.is_today)

        prescription = Prescription.objects.get(consultation=consultation)
        self.assertEqual(prescription.patient, self.patient)
        self.assertEqual(prescription.prescription_text, 'Prescription still saves')

        self.client.logout()
        self.client.login(username='task_patient', password='pass1234')
        dashboard_response = self.client.get(reverse('patient_dashboard'))
        self.assertEqual(dashboard_response.context['total_tasks'], 2)
        self.assertEqual(dashboard_response.context['completed_tasks'], 0)
        self.assertEqual(dashboard_response.context['completed_count'], 0)
        self.assertContains(dashboard_response, '0/2 Completed')
        self.assertNotContains(dashboard_response, 'old dashboard task')
        self.assertContains(dashboard_response, 'Sleep Schedule')
        self.assertContains(dashboard_response, 'Take Medication')

    def test_save_consultation_data_accepts_form_daily_tasks_json(self):
        old_consultation = self.make_consultation()
        self.replace_tasks(old_consultation, 'old form task')
        consultation = self.make_consultation()
        self.client.login(username='task_doctor', password='pass1234')

        response = self.client.post(
            reverse('save_consultation_data'),
            data={
                'appointment_id': consultation.appointment_id,
                'patient_id': self.patient.id,
                'daily_tasks_json': json.dumps([
                    {
                        'title': 'Form Sleep Schedule',
                        'description': 'Maintain sleep schedule',
                        'category': 'lifestyle',
                        'duration_days': 2,
                        'priority': 'medium',
                    },
                    {
                        'title': 'Form Take Medication',
                        'description': 'Take medicine on time',
                        'category': 'medical',
                        'duration_days': 4,
                        'priority': 'high',
                    },
                ]),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.assertEqual(response.json()['tasks_saved'], 2)
        self.assertEqual(
            list(DailyTask.objects.filter(patient=self.patient, is_active=True).order_by('title').values_list('title', flat=True)),
            ['Form Sleep Schedule', 'Form Take Medication'],
        )

    def test_repeated_consultation_save_does_not_duplicate_tasks(self):
        consultation = self.make_consultation()
        self.client.login(username='task_doctor', password='pass1234')
        payload = {
            'appointmentId': consultation.appointment_id,
            'patientId': self.patient.id,
            'daily_tasks': [
                {'title': 'Duplicate Safe Sleep', 'description': 'Sleep routine', 'category': 'mental', 'duration_days': 2},
                {'title': 'Duplicate Safe Breathing', 'description': 'Breathing practice', 'category': 'mental', 'duration_days': 2},
            ],
        }

        first_response = self.client.post(
            reverse('save_consultation_data'),
            data=json.dumps(payload),
            content_type='application/json',
        )
        second_response = self.client.post(
            reverse('save_consultation_data'),
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(
            DailyTask.objects.filter(patient=self.patient, consultation=consultation, is_active=True).count(),
            2,
        )
        self.assertEqual(
            DailyTask.objects.filter(patient=self.patient, consultation=consultation).values('title').distinct().count(),
            2,
        )

    def test_consultation_room_renders_save_all_task_serializer(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            appointment_date=timezone.now(),
            status='confirmed',
            consultation_fee=800,
        )
        Consultation.objects.create(
            appointment=appointment,
            room_name=f'task-room-{appointment.id}',
            start_time=timezone.now(),
        )
        self.client.login(username='task_doctor', password='pass1234')

        response = self.client.get(reverse('consultation_room', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="saveAllData"')
        self.assertContains(response, 'id="dailyTasksJson"')
        self.assertContains(response, 'daily_tasks: selectedTasks')
        self.assertContains(response, 'daily_tasks_json:')
        self.assertContains(response, 'tasks: selectedTasks')
        self.assertContains(response, "source: item.dataset.source || 'custom'")
        self.assertNotContains(response, 'Implementation depends on how you track selected tasks')

    def test_task_completion_is_idempotent_and_limited_to_owner_active_tasks(self):
        self.replace_tasks(self.make_consultation(), 'daily reflection')
        task = DailyTask.objects.get(title='daily reflection')
        self.client.login(username='task_patient', password='pass1234')

        first_response = self.client.post(reverse('complete_daily_task', args=[task.id]))
        second_response = self.client.post(reverse('complete_daily_task', args=[task.id]))

        self.assertJSONEqual(
            first_response.content,
            {
                'success': True,
                'message': 'Task marked as completed!',
                'completed_at': TaskCompletion.objects.get(daily_task=task).completed_at.strftime('%I:%M %p'),
            },
        )
        self.assertEqual(second_response.json()['error'], 'Task already completed')
        self.assertEqual(TaskCompletion.objects.filter(daily_task=task, completion_date=timezone.localdate()).count(), 1)

        other_patient = User.objects.create_user(
            username='other_patient',
            password='pass1234',
            email='other@example.com',
            role='patient',
        )
        self.client.logout()
        self.client.login(username='other_patient', password='pass1234')
        unauthorized_response = self.client.post(reverse('complete_daily_task', args=[task.id]))

        self.assertFalse(unauthorized_response.json()['success'])
        self.assertEqual(TaskCompletion.objects.filter(patient=other_patient).count(), 0)

        task.is_active = False
        task.save(update_fields=['is_active'])
        self.client.logout()
        self.client.login(username='task_patient', password='pass1234')
        inactive_response = self.client.post(reverse('complete_daily_task', args=[task.id]))
        self.assertFalse(inactive_response.json()['success'])

    def test_task_completion_at_any_time_is_accepted(self):
        self.replace_tasks(self.make_consultation(), 'windowed task')
        task = DailyTask.objects.get(title='windowed task')
        self.client.login(username='task_patient', password='pass1234')

        # We removed the time window, so the request should always succeed regardless of time.
        response = self.client.post(reverse('complete_daily_task', args=[task.id]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.assertTrue(TaskCompletion.objects.filter(daily_task=task, is_completed=True).exists())




class ConsultationRoomFlowTests(TestCase):
    def test_presentation_status_completed_with_doctor_no_patient_returns_unattended(self):
        appointment = self.make_appointment(status='completed')
        consultation = Consultation.objects.create(appointment=appointment)
        consultation.doctor_joined_at = timezone.now()
        consultation.patient_join_count = 0
        consultation.save()
        from home.views import get_presentation_status
        self.assertEqual(get_presentation_status(appointment), 'Unattended')

    def test_presentation_status_completed_with_both_joined_returns_completed(self):
        appointment = self.make_appointment(status='completed')
        consultation = Consultation.objects.create(appointment=appointment)
        consultation.doctor_joined_at = timezone.now()
        consultation.patient_joined_at = timezone.now()
        consultation.patient_join_count = 1
        consultation.save()
        from home.views import get_presentation_status
        self.assertEqual(get_presentation_status(appointment), 'Completed')

    def test_presentation_status_patient_joined_waiting_room_but_no_active_video(self):
        appointment = self.make_appointment(status='completed')
        consultation = Consultation.objects.create(appointment=appointment)
        consultation.doctor_joined_at = timezone.now()
        consultation.patient_joined_at = timezone.now() # Patient was in waiting room
        consultation.patient_join_count = 0              # But never joined video
        consultation.save()
        from home.views import get_presentation_status
        self.assertEqual(get_presentation_status(appointment), 'Unattended')
        
    def test_presentation_status_legacy_completed_without_consultation_returns_completed(self):
        appointment = self.make_appointment(status='completed')
        from home.views import get_presentation_status
        self.assertEqual(get_presentation_status(appointment), 'Completed')

    def setUp(self):
        self.patient = User.objects.create_user(
            username='room_patient',
            password='pass1234',
            email='room_patient@example.com',
            role='patient',
        )
        self.other_patient = User.objects.create_user(
            username='other_room_patient',
            password='pass1234',
            email='other_room_patient@example.com',
            role='patient',
        )
        self.doctor_user = User.objects.create_user(
            username='room_doctor',
            password='pass1234',
            email='room_doctor@example.com',
            role='doctor',
        )
        self.other_doctor_user = User.objects.create_user(
            username='other_room_doctor',
            password='pass1234',
            email='other_room_doctor@example.com',
            role='doctor',
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            name='Dr. Room Doctor',
            qualification='MBBS',
            years_of_experience=5,
            consultation_fee=800,
            license_number='ROOM-DOC-1',
        )
        self.other_doctor = Doctor.objects.create(
            user=self.other_doctor_user,
            name='Dr. Other Room Doctor',
            qualification='MBBS',
            years_of_experience=5,
            consultation_fee=800,
            license_number='ROOM-DOC-2',
        )

    def make_appointment(self, offset_minutes=0, status='confirmed', meeting_id='room-flow', appointment_date=None):
        return Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            appointment_date=appointment_date or timezone.now() + timedelta(minutes=offset_minutes),
            status=status,
            consultation_fee=800,
            meeting_id=meeting_id,
            meeting_link=f'/consultation/{meeting_id}/',
        )

    def test_patient_and_doctor_join_same_room_and_status_becomes_in_progress(self):
        appointment = self.make_appointment(meeting_id='shared-room-1')

        self.client.login(username='room_patient', password='pass1234')
        patient_response = self.client.get(reverse('consultation_room', args=[appointment.id]))
        self.assertEqual(patient_response.status_code, 200)
        self.assertContains(patient_response, 'Waiting for consultation to start')
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertEqual(consultation.room_name, 'shared-room-1')
        self.assertIsNone(consultation.patient_joined_at)
        self.assertIsNone(consultation.doctor_joined_at)
        self.assertEqual(Appointment.objects.get(id=appointment.id).status, 'waiting')

        patient_join = self.client.post(
            reverse('register_consultation_join', args=[appointment.id]),
            data=json.dumps({'confirmed_join': True}),
            content_type='application/json'
        )
        self.assertEqual(patient_join.status_code, 200)
        consultation.refresh_from_db()
        self.assertIsNotNone(consultation.patient_joined_at)
        self.assertIsNone(consultation.doctor_joined_at)

        self.client.logout()
        self.client.login(username='room_doctor', password='pass1234')
        doctor_response = self.client.get(reverse('consultation_room', args=[appointment.id]))
        self.assertEqual(doctor_response.status_code, 200)
        doctor_join = self.client.post(reverse('start_consultation', args=[appointment.id]))
        self.assertEqual(doctor_join.status_code, 200)
        consultation.refresh_from_db()
        appointment.refresh_from_db()
        self.assertEqual(consultation.room_name, 'shared-room-1')
        self.assertIsNotNone(consultation.doctor_joined_at)
        self.assertIsNotNone(consultation.started_at)
        self.assertEqual(consultation.status, 'in_progress')
        self.assertEqual(appointment.status, 'in_progress')

        join_response = self.client.post(
            reverse('register_consultation_join', args=[appointment.id]),
            data=json.dumps({'confirmed_join': True}),
            content_type='application/json'
        )
        self.assertEqual(join_response.status_code, 200)
        self.assertTrue(join_response.json()['allowed'])
        self.assertTrue(join_response.json()['video_ready'])
        consultation.refresh_from_db()
        self.assertEqual(consultation.doctor_join_count, 1)

    def test_unauthorized_patient_and_doctor_are_blocked(self):
        appointment = self.make_appointment(meeting_id='secure-room')

        self.client.login(username='other_room_patient', password='pass1234')
        patient_response = self.client.get(reverse('consultation_room', args=[appointment.id]))
        self.assertEqual(patient_response.status_code, 403)

        self.client.logout()
        self.client.login(username='other_room_doctor', password='pass1234')
        doctor_response = self.client.get(reverse('consultation_room', args=[appointment.id]))
        self.assertEqual(doctor_response.status_code, 403)

    def test_doctor_message_requires_existing_patient_relationship(self):
        self.client.login(username='room_doctor', password='pass1234')
        unrelated_response = self.client.post(
            reverse('send_message'),
            data=json.dumps({'patient_id': self.other_patient.id, 'message': 'Hello'}),
            content_type='application/json',
        )
        self.assertEqual(unrelated_response.status_code, 403)

        self.make_appointment(meeting_id='message-room')
        related_response = self.client.post(
            reverse('send_message'),
            data=json.dumps({'patient_id': self.patient.id, 'message': 'Please check your task list.'}),
            content_type='application/json',
        )

        self.assertEqual(related_response.status_code, 200)
        self.assertTrue(Notification.objects.filter(user=self.patient, notification_type='message').exists())

    def test_room_blocks_fifteen_minutes_before_appointment(self):
        appointment = self.make_appointment(offset_minutes=15, meeting_id='future-room')
        self.client.login(username='room_patient', password='pass1234')

        response = self.client.get(reverse('consultation_room', args=[appointment.id]))

        self.assertEqual(response.status_code, 423)
        self.assertContains(response, 'Available 10 minutes before appointment.', status_code=423)
        self.assertFalse(Consultation.objects.filter(appointment=appointment).exists())
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, 'confirmed')

    def test_room_opens_five_minutes_before_as_waiting_room(self):
        appointment = self.make_appointment(offset_minutes=5, meeting_id='waiting-room')
        self.client.login(username='room_patient', password='pass1234')

        response = self.client.get(reverse('consultation_room', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Waiting for consultation to start')
        consultation = Consultation.objects.get(appointment=appointment)
        appointment.refresh_from_db()
        self.assertIsNone(consultation.patient_joined_at)

        join_response = self.client.post(reverse('register_consultation_join', args=[appointment.id]))
        self.assertEqual(join_response.status_code, 200)
        consultation.refresh_from_db()
        self.assertIsNotNone(consultation.patient_joined_at)
        self.assertIsNone(consultation.started_at)
        self.assertEqual(consultation.status, 'waiting')
        self.assertEqual(appointment.status, 'waiting')

    def test_doctor_pages_disable_link_before_room_opens(self):
        appointment = self.make_appointment(offset_minutes=45, meeting_id='doctor-link-room')
        consultation_url = reverse('consultation_room', args=[appointment.id])
        self.client.login(username='room_doctor', password='pass1234')

        dashboard_response = self.client.get(reverse('doctor_dashboard'))
        appointments_response = self.client.get(reverse('doctor_appointments'))

        self.assertEqual(dashboard_response.status_code, 200)
        self.assertEqual(appointments_response.status_code, 200)
        self.assertNotContains(dashboard_response, consultation_url)
        self.assertContains(dashboard_response, 'Available 10 minutes before appointment.')
        self.assertContains(appointments_response, 'Available 10 minutes before appointment.')

    def test_doctor_pages_enable_waiting_room_link_after_room_opens(self):
        appointment = self.make_appointment(offset_minutes=5, meeting_id='doctor-waiting-link')
        consultation_url = reverse('consultation_room', args=[appointment.id])
        self.client.login(username='room_doctor', password='pass1234')

        dashboard_response = self.client.get(reverse('doctor_dashboard'))
        appointments_response = self.client.get(reverse('doctor_appointments'))

        self.assertContains(dashboard_response, "startEarlySession('{}')".format(appointment.id))
        self.assertContains(dashboard_response, 'Start Early Session')
        self.assertContains(appointments_response, "startEarlySession('{}')".format(appointment.id))
        self.assertContains(appointments_response, 'Start Early Session')

    def test_at_scheduled_time_patient_waits_and_is_not_completed(self):
        appointment = self.make_appointment(meeting_id='exact-time-room')
        self.client.login(username='room_patient', password='pass1234')

        response = self.client.get(reverse('consultation_room', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        appointment.refresh_from_db()
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertEqual(appointment.status, 'waiting')
        self.assertEqual(consultation.status, 'waiting')
        self.assertIsNone(consultation.completed_at)

    def test_doctor_can_start_at_scheduled_time_without_patient(self):
        appointment = self.make_appointment(meeting_id='doctor-start-room')
        self.client.login(username='room_doctor', password='pass1234')
        self.assertContains(self.client.get(reverse('consultation_room', args=[appointment.id])), 'startConsultationBtn')

        response = self.client.post(reverse('start_consultation', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['started'])
        appointment.refresh_from_db()
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertEqual(appointment.status, 'in_progress')
        self.assertEqual(consultation.status, 'in_progress')
        self.assertIsNotNone(consultation.started_at)

    def test_doctor_cannot_start_before_scheduled_time(self):
        appointment = self.make_appointment(offset_minutes=5, meeting_id='early-doctor-room')
        self.client.login(username='room_doctor', password='pass1234')
        self.client.get(reverse('consultation_room', args=[appointment.id]))

        response = self.client.post(reverse('start_consultation', args=[appointment.id]))

        self.assertEqual(response.status_code, 403)
        self.assertIn('scheduled appointment time', response.json()['error'])
        appointment.refresh_from_db()
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertEqual(appointment.status, 'waiting')
        self.assertIsNone(consultation.started_at)

    def test_doctor_leaving_waiting_room_before_start_does_not_complete(self):
        appointment = self.make_appointment(offset_minutes=5, meeting_id='early-leave-room')
        self.client.login(username='room_doctor', password='pass1234')
        self.client.get(reverse('consultation_room', args=[appointment.id]))
        self.client.post(reverse('participant_left_consultation', args=[appointment.id]))
        consultation = Consultation.objects.get(appointment=appointment)
        consultation.doctor_left_at = timezone.now() - timedelta(minutes=4)
        consultation.save(update_fields=['doctor_left_at'])

        response = self.client.get(reverse('consultation_status', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['completed'])
        appointment.refresh_from_db()
        consultation.refresh_from_db()
        self.assertEqual(appointment.status, 'waiting')
        self.assertEqual(consultation.status, 'waiting')
        self.assertFalse(consultation.auto_complete_after_doctor_left)

    def test_twenty_minutes_after_appointment_time_is_still_valid(self):
        appointment = self.make_appointment(offset_minutes=-20, meeting_id='twenty-minute-valid-room')
        self.client.login(username='room_patient', password='pass1234')

        response = self.client.get(reverse('consultation_room', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        appointment.refresh_from_db()
        self.assertNotIn(appointment.status, {'completed', 'expired', 'incomplete'})

    def test_never_started_room_marks_incomplete_after_sixty_minutes(self):
        appointment = self.make_appointment(offset_minutes=-61, meeting_id='expired-room')
        self.client.login(username='room_patient', password='pass1234')

        response = self.client.get(reverse('consultation_room', args=[appointment.id]))

        self.assertEqual(response.status_code, 423)
        self.assertContains(response, 'Consultation Unavailable', status_code=423)
        appointment.refresh_from_db()
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertEqual(appointment.status, 'incomplete')
        self.assertEqual(consultation.status, 'incomplete')
        self.assertIsNotNone(consultation.expired_at)

    def test_only_assigned_doctor_completes_consultation(self):
        appointment = self.make_appointment(meeting_id='complete-room')
        self.client.login(username='room_patient', password='pass1234')
        patient_complete = self.client.post(reverse('complete_consultation', args=[appointment.id]))
        self.assertEqual(patient_complete.status_code, 403)

        self.client.logout()
        self.client.login(username='room_doctor', password='pass1234')
        self.client.get(reverse('consultation_room', args=[appointment.id]))
        response = self.client.post(reverse('complete_consultation', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        appointment.refresh_from_db()
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertEqual(appointment.status, 'completed')
        self.assertEqual(consultation.status, 'completed')
        self.assertIsNotNone(consultation.completed_at)

    def test_status_time_window_does_not_complete_without_doctor_action(self):
        appointment = self.make_appointment(meeting_id='not-auto-complete-room')
        self.client.login(username='room_patient', password='pass1234')
        self.client.get(reverse('consultation_room', args=[appointment.id]))

        status_response = self.client.get(reverse('consultation_status', args=[appointment.id]))

        self.assertEqual(status_response.status_code, 200)
        self.assertFalse(status_response.json()['completed'])
        appointment.refresh_from_db()
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertNotEqual(appointment.status, 'completed')
        self.assertNotEqual(consultation.status, 'completed')

    def test_patient_mark_completed_endpoint_does_not_complete_video_consultation(self):
        appointment = self.make_appointment(meeting_id='patient-complete-blocked-room')
        self.client.login(username='room_patient', password='pass1234')

        response = self.client.post(reverse('mark_appointment_completed', args=[appointment.id]))

        self.assertEqual(response.status_code, 403)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, 'confirmed')

    def test_save_notes_creates_stable_consultation_room(self):
        appointment = self.make_appointment(meeting_id='notes-room')
        self.client.login(username='room_doctor', password='pass1234')

        response = self.client.post(
            reverse('save_consultation_notes', args=[appointment.id]),
            data=json.dumps({'notes': 'Patient reports better sleep.'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertEqual(consultation.room_name, 'notes-room')
        self.assertEqual(consultation.notes, 'Patient reports better sleep.')

    def test_consultation_status_endpoint_reports_joined_participants(self):
        appointment = self.make_appointment(meeting_id='status-room')
        consultation = Consultation.objects.create(
            appointment=appointment,
            room_name='status-room',
            patient_joined_at=timezone.now(),
            status='waiting',
        )
        self.client.login(username='room_doctor', password='pass1234')

        response = self.client.get(reverse('consultation_status', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['patient_joined'])
        self.assertFalse(response.json()['doctor_joined'])
        self.assertFalse(response.json()['started'])
        self.assertEqual(response.json()['room_name'], 'status-room')

    def test_doctor_start_endpoint_marks_consultation_started(self):
        appointment = self.make_appointment(meeting_id='start-room')
        self.client.login(username='room_doctor', password='pass1234')
        self.client.get(reverse('consultation_room', args=[appointment.id]))

        response = self.client.post(reverse('start_consultation', args=[appointment.id]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['started'])
        consultation = Consultation.objects.get(appointment=appointment)
        appointment.refresh_from_db()
        self.assertIsNotNone(consultation.doctor_joined_at)
        self.assertIsNotNone(consultation.started_at)
        self.assertEqual(consultation.status, 'in_progress')
        self.assertEqual(appointment.status, 'in_progress')

    def test_join_attempt_limit_is_unbounded(self):
        appointment = self.make_appointment(meeting_id='limit-room')
        self.client.login(username='room_doctor', password='pass1234')
        self.client.post(reverse('start_consultation', args=[appointment.id]))

        for i in range(5):
            response = self.client.post(
                reverse('register_consultation_join', args=[appointment.id]),
                data=json.dumps({'confirmed_join': True}),
                content_type='application/json'
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['remaining_attempts'], 999)
            
    def test_preflight_join_does_not_increment_count(self):
        appointment = self.make_appointment(meeting_id='preflight-room')
        self.client.login(username='room_patient', password='pass1234')
        
        # Patient waits for consultation to start
        response = self.client.post(
            reverse('register_consultation_join', args=[appointment.id]),
            data=json.dumps({'confirmed_join': False}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 200)
        
        consultation = Consultation.objects.get(appointment=appointment)
        self.assertEqual(consultation.patient_join_count, 0)

    def test_doctor_left_auto_completes_after_grace_period(self):
        appointment = self.make_appointment(meeting_id='doctor-left-room')
        self.client.login(username='room_doctor', password='pass1234')
        self.client.post(reverse('start_consultation', args=[appointment.id]))
        self.client.post(
            reverse('register_consultation_join', args=[appointment.id]),
            data=json.dumps({'confirmed_join': True}),
            content_type='application/json'
        )
        left_response = self.client.post(
            reverse('participant_left_consultation', args=[appointment.id]),
            data=json.dumps({'role': 'doctor'}),
            content_type='application/json',
        )
        self.assertEqual(left_response.status_code, 200)
        consultation = Consultation.objects.get(appointment=appointment)
        consultation.doctor_left_at = timezone.now() - timedelta(minutes=4)
        consultation.save(update_fields=['doctor_left_at'])

        status_response = self.client.get(reverse('consultation_status', args=[appointment.id]))

        self.assertEqual(status_response.status_code, 200)
        self.assertTrue(status_response.json()['completed'])
        self.assertFalse(status_response.json()['doctor_left'])
        appointment.refresh_from_db()
        consultation.refresh_from_db()
        self.assertEqual(appointment.status, 'completed')
        self.assertEqual(consultation.status, 'completed')
        self.assertIsNotNone(consultation.completed_at)


class CurrentAssessmentConfigurationTests(TestCase):
    """Regression coverage for the final 10-question assessment configuration."""

    def setUp(self):
        self.patient = User.objects.create_user(
            username='ten_question_patient',
            email='ten_question_patient@example.com',
            password='TestPass123!',
            role='patient',
            age=24,
            gender='female',
        )
        self.client.force_login(self.patient)

    def test_assessment_renders_ten_scored_questions_in_track_order(self):
        response = self.client.get(reverse('assessment'))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['assessment_setup_error'])
        scored_questions = [
            question for question in response.context['questions']
            if 1 <= question.track_number <= 10
        ]
        self.assertEqual(len(scored_questions), 10)
        self.assertEqual(
            [question.track_number for question in scored_questions],
            list(range(1, 11)),
        )


class HomepageDoctorOrderingTests(TestCase):
    """Protect the presentation-only doctor order used on the public homepage."""

    def _create_doctor(self, doctor_id, username, display_name, *, experience=5, availability_score=5):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@example.com',
            password='TestPass123!',
            role='doctor',
        )
        return Doctor.objects.create(
            id=doctor_id,
            user=user,
            name=display_name,
            qualification='Mental health professional',
            years_of_experience=experience,
            consultation_fee=1500,
            available_online=True,
            is_available=True,
            availability_score=availability_score,
        )

    def test_homepage_prioritizes_shoumik_arif_samir_adnan_sakib_order(self):
        shoumik = self._create_doctor(4, 'home_shoumik', 'Shoumik Barua')
        arif = self._create_doctor(5, 'home_arif', 'Arif Babu')
        samir = self._create_doctor(6, 'home_samir', 'Samir Alam')
        adnan = self._create_doctor(2, 'home_adnan', 'Adnan Faruque')
        sakib = self._create_doctor(7, 'home_sakib', 'Nazmus Sakib')
        self._create_doctor(
            20,
            'home_extra',
            'Extra Doctor',
            experience=30,
            availability_score=5,
        )

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        ordered_ids = [doctor.id for doctor in response.context['top_doctors']]
        self.assertEqual(
            ordered_ids[:5],
            [shoumik.id, arif.id, samir.id, adnan.id, sakib.id],
        )


class FinalBlogSemanticSearchTests(TestCase):
    """Coverage for the current semantic blog-search behaviour."""

    def setUp(self):
        cache.clear()
        doctor_user = User.objects.create_user(
            username='blogdoctor',
            email='blogdoctor@example.com',
            password='TestPass123!',
            role='doctor',
        )
        self.doctor = Doctor.objects.create(
            user=doctor_user,
            name='Blog Doctor',
            qualification='MBBS, Psychiatry',
            consultation_fee=1500,
        )

        now = timezone.now()
        self.sleep_blog = BlogPost.objects.create(
            title='Better Sleep Habits for Restful Nights',
            excerpt='Practical sleep hygiene ideas for improving rest.',
            content='A regular sleep schedule and a calm bedtime routine can support healthier sleep habits.',
            author=self.doctor,
            category='sleep',
            status='published',
            published_at=now,
        )
        self.anxiety_blog = BlogPost.objects.create(
            title='Understanding Anxiety and Everyday Stress',
            excerpt='Recognize common stress patterns and supportive coping strategies.',
            content='Anxiety and stress can affect concentration and daily routines.',
            author=self.doctor,
            category='anxiety',
            status='published',
            published_at=now,
        )
        self.hidden_blog = BlogPost.objects.create(
            title='Hidden Sleep Article',
            excerpt='This article should not appear in the public blog view.',
            content='Hidden article content about sleep.',
            author=self.doctor,
            category='sleep',
            status='published',
            is_hidden=True,
            published_at=now,
        )
        self.draft_blog = BlogPost.objects.create(
            title='Draft Sleep Article',
            excerpt='This draft should not appear in the public blog view.',
            content='Draft article content about sleep.',
            author=self.doctor,
            category='sleep',
            status='draft',
        )

    def public_blogs(self):
        return BlogPost.objects.filter(status='published', is_hidden=False)

    @patch('home.blog_search.ai_chat')
    def test_local_semantic_normalization_maps_insomnia_to_sleep_without_ai(self, mock_ai):
        from .blog_search import search_blogs

        results = search_blogs('insomnia', self.public_blogs())

        self.assertTrue(results)
        self.assertEqual(results[0].id, self.sleep_blog.id)
        mock_ai.assert_not_called()

    @patch('home.blog_search.ai_chat')
    def test_semantic_rescue_can_return_relevant_blog_for_natural_language_query(self, mock_ai):
        from .blog_search import search_blogs

        mock_ai.return_value = f'MATCHES: {self.sleep_blog.id}'
        results = search_blogs(
            'my thoughts keep racing late every evening',
            self.public_blogs(),
        )

        self.assertEqual([blog.id for blog in results], [self.sleep_blog.id])
        mock_ai.assert_called_once()

    @patch('home.blog_search.ai_chat')
    def test_semantic_rescue_ignores_blog_ids_not_in_public_set(self, mock_ai):
        from .blog_search import search_blogs

        mock_ai.return_value = 'MATCHES: 999999'
        results = search_blogs(
            'please find something useful for this completely vague concern',
            self.public_blogs(),
        )

        self.assertEqual(results, [])
        mock_ai.assert_called_once()

    def test_public_blog_page_excludes_hidden_and_draft_posts(self):
        response = self.client.get(reverse('blogs'))

        self.assertEqual(response.status_code, 200)
        visible_ids = [blog.id for blog in response.context['all_blogs']]
        self.assertIn(self.sleep_blog.id, visible_ids)
        self.assertIn(self.anxiety_blog.id, visible_ids)
        self.assertNotIn(self.hidden_blog.id, visible_ids)
        self.assertNotIn(self.draft_blog.id, visible_ids)

    def test_blog_detail_increments_view_count(self):
        before = self.sleep_blog.views_count

        response = self.client.get(reverse('blog_detail', args=[self.sleep_blog.slug]))

        self.assertEqual(response.status_code, 200)
        self.sleep_blog.refresh_from_db()
        self.assertEqual(self.sleep_blog.views_count, before + 1)


class FinalAIQuickSummaryTests(TestCase):
    """Coverage for the current patient-only AI Quick Summary endpoint."""

    def setUp(self):
        cache.clear()
        doctor_user = User.objects.create_user(
            username='summarydoctor',
            email='summarydoctor@example.com',
            password='TestPass123!',
            role='doctor',
        )
        self.doctor_user = doctor_user
        self.doctor = Doctor.objects.create(
            user=doctor_user,
            name='Summary Doctor',
            qualification='MBBS, Psychiatry',
            consultation_fee=1500,
        )
        self.blog = BlogPost.objects.create(
            title='Simple Grounding Practices',
            excerpt='A short article about grounding and mindful attention.',
            content='Grounding can help a person bring attention back to the present moment.',
            author=self.doctor,
            category='mindfulness',
            status='published',
            published_at=timezone.now(),
        )
        self.patient = User.objects.create_user(
            username='summarypatient',
            email='summarypatient@example.com',
            password='TestPass123!',
            role='patient',
        )

    def summary_url(self):
        return reverse('blog_ai_summary', args=[self.blog.slug])

    def test_ai_quick_summary_rejects_anonymous_user(self):
        response = self.client.post(self.summary_url())

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()['success'])

    def test_ai_quick_summary_rejects_logged_in_non_patient(self):
        self.client.force_login(self.doctor_user)

        response = self.client.post(self.summary_url())

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()['success'])

    @patch('home.views.generate_blog_summary')
    def test_ai_quick_summary_returns_summary_and_three_takeaways_for_patient(self, mock_summary):
        mock_summary.return_value = {
            'summary': 'A concise summary grounded in the article.',
            'takeaways': ['Point one', 'Point two', 'Point three'],
        }
        self.client.force_login(self.patient)

        response = self.client.post(self.summary_url())

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        self.assertEqual(len(payload['data']['takeaways']), 3)
        mock_summary.assert_called_once_with(self.blog)

    @patch('home.views.generate_blog_summary', return_value=None)
    def test_ai_quick_summary_fails_safely_when_provider_is_unavailable(self, _mock_summary):
        self.client.force_login(self.patient)

        response = self.client.post(self.summary_url())

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload['success'])
        self.assertIn('temporarily unavailable', payload['message'])

    @patch('home.views.generate_blog_summary', side_effect=RuntimeError('provider failure'))
    def test_ai_quick_summary_does_not_expose_internal_exception(self, _mock_summary):
        self.client.force_login(self.patient)

        response = self.client.post(self.summary_url())

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload['success'])
        self.assertNotIn('provider failure', payload['message'])
        self.assertIn('temporarily unavailable', payload['message'])
