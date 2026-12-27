from __future__ import annotations

from copy import deepcopy

from django.db import transaction
from django.db.models import Q

from .assessment_i18n import (
    GENERAL_QUESTION_TRANSLATIONS,
    GENERAL_QUESTION_TRANSLATIONS_BN,
    STANDARD_OPTION_CHOICES,
    STANDARD_OPTION_CHOICES_BN,
)
from .models import AssessmentAnswer, AssessmentQuestion


CORE_ASSESSMENT_WARNING = (
    'Core assessment questions cannot be deleted because they are required for patient assessment.'
)

# Short screening questionnaire inspired by PHQ-9 and GAD-7 concepts.
# It is not a diagnostic tool; it is designed for MindLift demonstration screening.
CORE_QUESTION_SPECS = [
    ("Over the last 2 weeks, how often have you had little interest or pleasure in doing things?", "Depression", 1),
    ("Over the last 2 weeks, how often have you felt down, depressed, or hopeless?", "Depression", 1),
    ("Over the last 2 weeks, how often have you felt tired or had little energy?", "Energy", 1),
    ("Over the last 2 weeks, how often have you felt bad about yourself or felt like a failure?", "Self-esteem", 1),
    ("Over the last 2 weeks, how often have you felt nervous, anxious, or on edge?", "Anxiety", 1),
    ("Over the last 2 weeks, how often have you found it difficult to control your worrying?", "Anxiety", 1),
    ("Over the last 2 weeks, how often have you worried too much about different things?", "Anxiety", 1),
    ("Over the last 2 weeks, how often have you experienced problems with your sleep?", "Sleep", 1),
    ("Over the last 2 weeks, how often have you had difficulty concentrating on tasks?", "Energy", 1),
    ("Over the last 2 weeks, how often have emotional difficulties affected your daily activities?", "Self-esteem", 1),
]



def _core_defaults(spec, order):
    question_text, category, weight = spec
    return {
        'question_text': question_text,
        'category': category,
        'weight_value': weight,
        'track_number': order,
        'question_type': 'likert_scale',
        'option_choices': deepcopy(STANDARD_OPTION_CHOICES),
        'option_choices_bn': deepcopy(STANDARD_OPTION_CHOICES_BN),
        'required': True,
        'is_required': order <= 7,
        'is_active': True,
        'reverse_scoring': False,
        'is_core': order <= 7,
        'core_order': order if order <= 7 else None,
    }



def _find_existing_core_question(spec):
    core_order = spec['core_order']
    matches = list(
        AssessmentQuestion.objects.filter(
            Q(is_core=True, core_order=core_order)
            | Q(track_number=core_order)
            | Q(question_text=spec['question_text'])
        ).order_by('-is_core', 'id')
    )
    primary = next(
        (question for question in matches if question.is_core and question.core_order == core_order),
        None,
    )
    if primary is None:
        primary = next(
            (question for question in matches if question.question_text == spec['question_text']),
            matches[0] if matches else None,
        )
    return primary, matches


def _merge_duplicate_question(primary, duplicate):
    for answer in AssessmentAnswer.objects.filter(question=duplicate):
        if AssessmentAnswer.objects.filter(
            assessment=answer.assessment,
            question=primary,
        ).exists():
            answer.delete()
        else:
            answer.question = primary
            answer.save(update_fields=['question'])
    AssessmentQuestion.objects.filter(pk=duplicate.pk).delete()


@transaction.atomic
def ensure_core_assessment_questions():
    summary = {'created': 0, 'repaired': 0, 'already_ok': 0}

    for order, spec in enumerate(CORE_QUESTION_SPECS, start=1):
        question_text, category, weight = spec
        question = AssessmentQuestion.objects.filter(track_number=order).first()
        defaults = _core_defaults(spec, order)

        if question is None:
            AssessmentQuestion.objects.create(**defaults)
            summary['created'] += 1
            continue

        changed = False
        for field_name, expected_value in defaults.items():
            if getattr(question, field_name) != expected_value:
                setattr(question, field_name, deepcopy(expected_value))
                changed = True

        if changed:
            question.save()
            summary['repaired'] += 1
        else:
            summary['already_ok'] += 1

    return summary


def get_active_core_questions():
    return list(
        AssessmentQuestion.objects.filter(
            is_active=True,
            track_number__gte=1,
            track_number__lte=10,
        ).order_by('track_number', 'id')[:10]
    )


def get_additional_assessment_questions():
    return list(
        AssessmentQuestion.objects.filter(
            is_active=True,
            track_number__gt=10,
        ).order_by('track_number', 'id')
    )
