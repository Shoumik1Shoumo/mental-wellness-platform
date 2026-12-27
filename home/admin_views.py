from functools import wraps

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, user_passes_test
from django.forms import formset_factory
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.contrib import messages
from django.views.decorators.http import require_http_methods
from django.db.models import Sum, Count
from django.contrib.admin.models import LogEntry
import json
from datetime import datetime, timedelta
from django.utils import timezone
from .models import (
    User, Doctor, DoctorSpecialization, Appointment, AssessmentQuestion, PatientAssessment, Payment,
    BlogPost, Consultation, PaymentReceiverAccount,
)
from .forms import AssessmentQuestionForm, AssessmentQuestionOptionForm
from .assessment_core import CORE_ASSESSMENT_WARNING
from .recommendation_engine import CORE_TRACKS, DYNAMIC_QUESTION_GROUPS

def _get_admin_appointment_snapshot():
    from home.views import _annotate_consultation_access, get_presentation_status
    qs = Appointment.objects.filter(
        patient__role='patient'
    ).select_related(
        'patient', 'doctor__user'
    ).order_by('-appointment_date')
    
    appointments = list(_annotate_consultation_access(qs))
    visible = []
    upcoming = active = completed = unattended = 0
    
    for appt in appointments:
        appt.presentation_status = get_presentation_status(appt)
        if appt.presentation_status:
            visible.append(appt)
            if appt.presentation_status == 'Upcoming':
                upcoming += 1
            elif appt.presentation_status == 'Active':
                active += 1
            elif appt.presentation_status == 'Completed':
                completed += 1
            elif appt.presentation_status == 'Unattended':
                unattended += 1
                
    return {
        'appointments': visible,
        'total': len(visible),
        'upcoming': upcoming,
        'active': active,
        'completed': completed,
        'unattended': unattended,
    }

def _get_admin_payment_queryset():
    return Payment.objects.filter(
        appointment__patient__role='patient'
    ).exclude(
        status='test_paid'
    )

# Custom decorator to check if user is a superuser for sensitive admin pages
def staff_required(view_func):
    @wraps(view_func)
    @user_passes_test(lambda user: user.is_authenticated and user.is_superuser)
    def wrapper(request, *args, **kwargs):
        return view_func(request, *args, **kwargs)
    return wrapper

@staff_required
def admin_dashboard(request):
    """
    Custom admin dashboard with statistics and enhanced UI
    """
    # Get statistics
    total_users = User.objects.count()
    
    # Only count assessments from users with the 'patient' role
    patient_assessments = PatientAssessment.objects.filter(patient__role='patient')
    total_assessments = patient_assessments.count()
    
    # Use canonical appointment snapshot
    appointment_metrics = _get_admin_appointment_snapshot()
    total_appointments = appointment_metrics['total']
    upcoming_appointments = appointment_metrics['upcoming']
    active_consultations = appointment_metrics['active']
    completed_consultations = appointment_metrics['completed']
    incomplete_consultations = appointment_metrics['unattended']
    
    # Canonical payments
    patient_payments = _get_admin_payment_queryset()
    total_payments = patient_payments.count()
    
    today = timezone.now()
    local_today = timezone.localdate()
    today_appointments = Appointment.objects.filter(
        patient__role='patient',
        appointment_date__date=local_today
    ).count()
    
    pending_consultations = Appointment.objects.filter(
        patient__role='patient',
        status__in=['confirmed', 'in_progress']
    ).count()
    
    # User growth analytics - last 6 months
    user_growth_labels = []
    user_growth_data = []
    
    for i in range(5, -1, -1):
        # Get month name and year
        month_date = today - timedelta(days=i*30)
        month_start = month_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if i > 0:
            month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        else:
            month_end = today
        
        # Count users created in this month
        month_count = User.objects.filter(
            date_joined__gte=month_start,
            date_joined__lte=month_end
        ).count()
        
        user_growth_labels.append(month_start.strftime('%b'))
        user_growth_data.append(month_count)
    
    # Weekly appointments analytics - last 7 days
    appointment_labels = []
    appointment_data = []
    
    # We want to use canonical appointments for the chart too.
    # To do this efficiently, we'll just check the dates of the canonical visible appointments.
    canonical_appts = appointment_metrics['appointments']
    
    for i in range(6, -1, -1):
        day_date = today - timedelta(days=i)
        day_start = day_date.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_date.replace(hour=23, minute=59, second=59, microsecond=999999)
        
        day_count = sum(1 for a in canonical_appts if day_start <= a.appointment_date <= day_end)
        
        appointment_labels.append(day_date.strftime('%a'))
        appointment_data.append(day_count)
        
    # Role distribution
    total_patients = User.objects.filter(role='patient').count()
    total_doctors = Doctor.objects.count()
    active_doctors = Doctor.objects.filter(is_available=True).count()
    paused_doctors = total_doctors - active_doctors
    total_admins = User.objects.filter(role='admin').count()

    # Content dashboard counts
    total_blogs = BlogPost.objects.count()
    published_blogs = BlogPost.objects.filter(status='published').count()
    
    # Real revenue data
    total_revenue = patient_payments.filter(status='completed').aggregate(
        total=Sum('amount')
    )['total'] or 0
    
    # Convert to int for display
    if total_revenue:
        total_revenue = int(total_revenue)

    default_receivers = {
        method: PaymentReceiverAccount.default_for_method(method)
        for method in ['bkash', 'nagad', 'card', 'bank']
    }
    
    # Extra calculations for the dashboard cards
    high_severe_assessments = patient_assessments.filter(stress_level__in=['high', 'severe']).count()
    otp_verified_payments = patient_payments.filter(otp_verified_at__isnull=False).count()
    total_assessment_questions = AssessmentQuestion.objects.count()
    active_assessment_questions = AssessmentQuestion.objects.filter(is_active=True).count()

    recent_payments = patient_payments.select_related(
        'appointment__patient',
        'appointment__doctor__user',
        'payment_receiver_account',
    ).order_by('-created_at')[:5]
    recent_users = User.objects.order_by('-date_joined')[:5]
    recent_appointments = sorted(
        canonical_appts,
        key=lambda appointment: appointment.created_at,
        reverse=True
    )[:5]
    recent_consultations = Consultation.objects.select_related(
        'appointment__patient',
        'appointment__doctor__user',
    ).order_by('-created_at')[:5]
    recent_activity = LogEntry.objects.select_related('content_type', 'user').order_by('-action_time')[:10]
    
    context = {
        'total_users': total_users,
        'total_appointments': total_appointments,
        'total_assessments': total_assessments,
        'high_severe_assessments': high_severe_assessments,
        'total_payments': total_payments,
        'otp_verified_payments': otp_verified_payments,
        'total_patients': total_patients,
        'total_doctors': total_doctors,
        'total_admins': total_admins,
        'total_revenue': total_revenue,
        'pending_consultations': pending_consultations,
        'local_today': local_today,
        'today_appointments': today_appointments,
        'upcoming_appointments': upcoming_appointments,
        'active_consultations': active_consultations,
        'completed_consultations': completed_consultations,
        'incomplete_consultations': incomplete_consultations,
        'total_blogs': total_blogs,
        'published_blogs': published_blogs,
        'default_receivers': default_receivers,
        'total_assessment_questions': total_assessment_questions,
        'active_assessment_questions': active_assessment_questions,
        'recent_payments': recent_payments,
        'recent_users': recent_users,
        'recent_appointments': recent_appointments,
        'recent_consultations': recent_consultations,
        'action_list': recent_activity,
        # Chart data - properly serialized for JavaScript
        'user_growth_labels': json.dumps(user_growth_labels),
        'user_growth_data': json.dumps(user_growth_data),
        'appointment_labels': json.dumps(appointment_labels),
        'appointment_data': json.dumps(appointment_data),
        'total_doctors': total_doctors,
        'active_doctors': active_doctors,
        'paused_doctors': paused_doctors,
        'title': 'Admin Dashboard',
    }
    
    return render(request, 'admin/admin_dashboard.html', context)

@staff_required
def users_detail(request):
    """
    Users management detail page
    """
    role_filter = request.GET.get('role')
    
    # Start with all users for counts
    all_users = User.objects.all().order_by('-date_joined')
    total_users = all_users.count()
    total_patients = all_users.filter(role='patient').count()
    total_doctors = all_users.filter(role='doctor').count()
    total_admins = all_users.filter(role='admin').count()
    
    # Filter users based on role parameter
    if role_filter:
        users = all_users.filter(role=role_filter)
    else:
        users = all_users
    
    context = {
        'users': users,
        'total_users': total_users,
        'total_patients': total_patients,
        'total_doctors': total_doctors,
        'total_admins': total_admins,
        'title': 'Users Management',
    }
    
    return render(request, 'admin/users_detail.html', context)

@staff_required
def doctors_detail(request):
    """
    Doctors management detail page
    """
    doctors = Doctor.objects.prefetch_related('specializations', 'primary_focuses').select_related('user').order_by('-created_at')
    total_doctors = doctors.count()
    active_doctors = doctors.filter(is_available=True).count()
    paused_doctors = total_doctors - active_doctors
    specialties = list(
        DoctorSpecialization.objects.filter(doctors__in=doctors).distinct().values_list('label', flat=True)
    )
    
    appointment_metrics = _get_admin_appointment_snapshot()
    total_appointments = appointment_metrics['total']
    
    context = {
        'doctors': doctors,
        'total_doctors': total_doctors,
        'active_doctors': active_doctors,
        'paused_doctors': paused_doctors,
        'specialties': specialties,
        'total_appointments': total_appointments,
        'title': 'Doctors Management',
    }
    
    return render(request, 'admin/doctors_detail.html', context)

@staff_required
def appointments_detail(request):
    """
    Appointments management detail page
    """
    appointment_metrics = _get_admin_appointment_snapshot()

    context = {
        'appointments': appointment_metrics['appointments'],
        'total_appointments': appointment_metrics['total'],
        'upcoming_appointments': appointment_metrics['upcoming'],
        'active_appointments': appointment_metrics['active'],
        'completed_appointments': appointment_metrics['completed'],
        'unattended_appointments': appointment_metrics['unattended'],
        'title': 'Appointments Management',
    }

    return render(request, 'admin/appointments_detail.html', context)

@staff_required
def assessments_detail(request):
    """
    Assessments management detail page
    """
    assessments = PatientAssessment.objects.filter(patient__role='patient').select_related('patient').order_by('-created_at')
    total_assessments = assessments.count()
    stress_counts = {
        level: assessments.filter(stress_level=level).count()
        for level, _label in PatientAssessment.STRESS_LEVEL_CHOICES
    }
    
    context = {
        'assessments': assessments,
        'questions': AssessmentQuestion.objects.order_by('track_number', 'category'),
        'total_questions': AssessmentQuestion.objects.count(),
        'total_assessments': total_assessments,
        'completed_assessments': total_assessments,
        'stress_counts': stress_counts,
        'stress_chart_labels': json.dumps([label for _level, label in PatientAssessment.STRESS_LEVEL_CHOICES]),
        'stress_chart_data': json.dumps([stress_counts[level] for level, _label in PatientAssessment.STRESS_LEVEL_CHOICES]),
        'title': 'Assessments Management',
    }
    
    return render(request, 'admin/assessments_detail.html', context)


def _assessment_question_option_initial(question=None):
    if not question:
        return [
            {'option_order': 1, 'option_text': 'Never', 'score': 0},
            {'option_order': 2, 'option_text': 'Rarely', 'score': 1},
            {'option_order': 3, 'option_text': 'Sometimes', 'score': 2},
            {'option_order': 4, 'option_text': 'Often', 'score': 3},
            {'option_order': 5, 'option_text': 'Always', 'score': 4},
        ]
    options = question.option_choices or []
    initial = []
    for index, option in enumerate(options, start=1):
        if isinstance(option, dict):
            initial.append({
                'option_order': option.get('option_order') or option.get('order') or index,
                'option_text': option.get('option_text') or option.get('text') or '',
                'score': option.get('score', ''),
            })
    return initial or [
        {'option_order': 1, 'option_text': '', 'score': ''},
        {'option_order': 2, 'option_text': '', 'score': ''},
    ]


def _assessment_question_formset(post_data=None, question=None):
    option_formset_cls = formset_factory(AssessmentQuestionOptionForm, extra=0, can_delete=True)
    prefix = 'options'
    if post_data is not None:
        return option_formset_cls(post_data, prefix=prefix)
    return option_formset_cls(prefix=prefix, initial=_assessment_question_option_initial(question))


def _assessment_question_common_context(request, question_form, option_formset, instance=None):
    return {
        'question_form': question_form,
        'option_formset': option_formset,
        'question': instance,
        'choice_based_types': {'single_choice', 'multiple_choice', 'likert_scale', 'yes_no'},
        'core_tracks': CORE_TRACKS,
        'dynamic_question_groups': DYNAMIC_QUESTION_GROUPS,
        'title': 'Assessment Question',
    }


@staff_required
def assessment_questions_manage(request):
    questions = AssessmentQuestion.objects.order_by('track_number', 'id')

    total_questions = AssessmentQuestion.objects.count()
    return render(request, 'admin/assessment_questions.html', {
        'questions': questions,
        'total_questions': total_questions,
        'dynamic_question_groups': DYNAMIC_QUESTION_GROUPS,
        'title': 'Assessment Questions',
    })


def _clean_assessment_options(option_formset):
    cleaned_options = [
        {**form.cleaned_data, '_source_order': index}
        for index, form in enumerate(option_formset, start=1)
        if form.cleaned_data and not form.cleaned_data.get('DELETE') and (form.cleaned_data.get('option_text') or '').strip()
    ]
    cleaned_options = sorted(
        cleaned_options,
        key=lambda item: (item.get('option_order') or item['_source_order'])
    )
    return [
        {
            'option_order': int(item.get('option_order') or index),
            'option_text': (item['option_text'] or '').strip(),
            'score': float(item['score']) if item.get('score') is not None else 0,
        }
        for index, item in enumerate(cleaned_options, start=1)
    ]


@staff_required
def assessment_question_add(request):
    if request.method == 'POST':
        question_form = AssessmentQuestionForm(request.POST)
        option_formset = _assessment_question_formset(request.POST)
        if question_form.is_valid() and option_formset.is_valid():
            question_type = question_form.cleaned_data['question_type']
            question_text = question_form.cleaned_data['question_text'].strip()
            track_number = question_form.cleaned_data['track_number']
            category = question_form.cleaned_data['category']
            duplicate_order = AssessmentQuestion.objects.exclude(
                id=getattr(question_form.instance, 'id', None)
            ).filter(track_number=track_number).exists()
            if duplicate_order:
                question_form.add_error('track_number', 'Another assessment question already uses this order number.')
            cleaned_options = _clean_assessment_options(option_formset)
            if question_type in {'single_choice', 'multiple_choice', 'likert_scale', 'yes_no'} and len(cleaned_options) < 2:
                question_form.add_error(None, 'Choice-based questions need at least two options.')
            if question_form.errors:
                pass
            else:
                question = question_form.save(commit=False)
                question.question_text = question_text
                question.option_choices = cleaned_options
                question.save()
                messages.success(request, 'Assessment question added successfully.')
                return redirect('assessment_questions_manage')
    else:
        question_form = AssessmentQuestionForm()
        option_formset = _assessment_question_formset()
    return render(request, 'admin/assessment_question_form.html', _assessment_question_common_context(request, question_form, option_formset))


@staff_required
def assessment_question_edit(request, question_id):
    question = get_object_or_404(AssessmentQuestion, id=question_id)
    if request.method == 'POST':
        question_form = AssessmentQuestionForm(request.POST, instance=question)
        option_formset = _assessment_question_formset(request.POST, question=question)
        if question_form.is_valid() and option_formset.is_valid():
            question_type = question_form.cleaned_data['question_type']
            category = question_form.cleaned_data['category']
            track_number = question_form.cleaned_data['track_number']
            duplicate_order = AssessmentQuestion.objects.exclude(id=question.id).filter(track_number=track_number).exists()
            if duplicate_order:
                question_form.add_error('track_number', 'Another assessment question already uses this order number.')
            cleaned_options = _clean_assessment_options(option_formset)
            if question_type in {'single_choice', 'multiple_choice', 'likert_scale', 'yes_no'} and len(cleaned_options) < 2:
                question_form.add_error(None, 'Choice-based questions need at least two options.')
            if not question_form.errors:
                updated_question = question_form.save(commit=False)
                updated_question.option_choices = cleaned_options
                if updated_question.is_core and not updated_question.is_active:
                    updated_question.is_active = True
                    messages.warning(request, 'Core assessment questions must remain active.')
                updated_question.save()
                messages.success(request, 'Assessment question updated successfully.')
                return redirect('assessment_questions_manage')
    else:
        question_form = AssessmentQuestionForm(instance=question)
        option_formset = _assessment_question_formset(question=question)
    return render(request, 'admin/assessment_question_form.html', _assessment_question_common_context(request, question_form, option_formset, question))


@staff_required
@require_http_methods(['POST'])
def assessment_question_toggle_status(request, question_id):
    question = get_object_or_404(AssessmentQuestion, id=question_id)
    if question.is_core:
        messages.warning(request, 'Core questions cannot be deactivated.')
        return redirect('assessment_questions_manage')
    
    question.is_active = not question.is_active
    question.save(update_fields=['is_active'])
    status_text = 'activated' if question.is_active else 'deactivated'
    messages.success(request, f'Assessment question successfully {status_text}.')
    return redirect('assessment_questions_manage')


@staff_required
@require_http_methods(['POST'])
def assessment_question_delete(request, question_id):
    question = get_object_or_404(AssessmentQuestion, id=question_id)
    if question.track_number <= 10:
        messages.warning(request, 'The original assessment questions cannot be deleted.')
        return redirect('assessment_questions_manage')
    if question.is_core:
        messages.warning(request, CORE_ASSESSMENT_WARNING)
        return redirect('assessment_questions_manage')
    question.delete()
    messages.success(request, 'Assessment question deleted successfully.')
    return redirect('assessment_questions_manage')


@staff_required
@require_http_methods(["POST"])
def toggle_doctor_availability(request, doctor_id):
    """
    Toggle doctor availability status via AJAX
    """
    try:
        doctor = get_object_or_404(Doctor, id=doctor_id)
        
        # Parse JSON data
        data = json.loads(request.body)
        new_availability = data.get('is_available', not doctor.is_available)
        
        # Update availability
        doctor.is_available = new_availability
        doctor.save()
        
        return JsonResponse({
            'success': True,
            'is_available': doctor.is_available,
            'message': 'Doctor availability updated successfully'
        })
        
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        }, status=400)

@staff_required
def admin_redirect(request):
    """
    Redirect to admin dashboard
    """
    return render(request, 'admin/admin_dashboard.html')

@staff_required
def admin_payments(request):
    """
    Admin payments management page with comprehensive payment details
    """
    # Get all payments with related data, filtering out non-patient payments and legacy test_paid
    payments = _get_admin_payment_queryset().select_related(
        'appointment__patient',
        'appointment__doctor__user'
    ).order_by('-created_at')

    # Calculate statistics
    paid_statuses = ['completed']
    total_payments = payments.count()
    
    # Calculate OTP verified payments count
    otp_verified_count = payments.filter(otp_verified_at__isnull=False).count()
    
    total_revenue = payments.filter(status__in=paid_statuses).aggregate(
        total=Sum('amount')
    )['total'] or 0
    
    total_commission = payments.filter(status__in=paid_statuses).aggregate(
        commission=Sum('admin_commission')
    )['commission'] or 0
    
    total_doctor_earnings = payments.filter(status__in=paid_statuses).aggregate(
        earnings=Sum('doctor_earning')
    )['earnings'] or 0
    
    # Payment status breakdown
    status_counts = {}
    for status, label in Payment.STATUS_CHOICES:
        if status not in ['test_paid', 'refunded']:
            status_counts[status] = payments.filter(status=status).count()
    
    # Recent transactions (last 10)
    recent_payments = payments[:10]
    
    # Monthly revenue data for charts
    today = timezone.now()
    monthly_revenue = []
    monthly_labels = []
    
    for i in range(6, -1, -1):
        month_date = today - timedelta(days=i*30)
        month_start = month_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if i > 0:
            month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        else:
            month_end = today
        
        month_revenue = payments.filter(
            status__in=paid_statuses,
            created_at__gte=month_start,
            created_at__lte=month_end
        ).aggregate(total=Sum('amount'))['total'] or 0
        
        monthly_labels.append(month_start.strftime('%b'))
        monthly_revenue.append(float(month_revenue))
    
    # Doctor earnings breakdown
    doctor_earnings = payments.filter(status__in=paid_statuses).values(
        'appointment__doctor__user__first_name',
        'appointment__doctor__user__last_name'
    ).annotate(
        total_earnings=Sum('doctor_earning'),
        total_appointments=Count('id')
    ).order_by('-total_earnings')[:10]
    
    context = {
        'payments': payments,
        'total_payments': total_payments,
        'otp_verified_count': otp_verified_count,
        'total_revenue': total_revenue,
        'total_commission': total_commission,
        'total_doctor_earnings': total_doctor_earnings,
        'status_counts': status_counts,
        'recent_payments': recent_payments,
        'monthly_labels': monthly_labels,
        'monthly_revenue': monthly_revenue,
        'doctor_earnings': doctor_earnings,
        'status_choices': Payment.STATUS_CHOICES,
    }
    
    return render(request, 'admin/admin_payments.html', context)
