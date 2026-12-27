import re

from django import forms

from .models import AssessmentQuestion, User


CHOICE_BASED_QUESTION_TYPES = {'single_choice', 'multiple_choice', 'likert_scale', 'yes_no'}


class AssessmentQuestionForm(forms.ModelForm):
    class Meta:
        model = AssessmentQuestion
        fields = [
            'category',
            'question_text',
            'question_type',
            'weight_value',
            'track_number',
            'is_core',
            'core_order',
        ]
        widgets = {
            'question_text': forms.Textarea(attrs={'rows': 4, 'placeholder': 'Write the patient-facing question text...'}),
            'question_type': forms.HiddenInput(),
            'track_number': forms.NumberInput(attrs={'min': 1}),
            'core_order': forms.NumberInput(attrs={'min': 1, 'max': 7}),
            'weight_value': forms.NumberInput(attrs={'min': 1}),
        }
        labels = {
            'track_number': 'Order / serial number',
            'weight_value': 'Question weight',
            'is_core': 'Protected core question',
            'core_order': 'Core order',
        }
        help_texts = {
            'category': 'Used by the existing scoring and doctor recommendation logic.',
            'weight_value': 'Patient score uses selected option value multiplied by this weight.',
            'track_number': 'The first ten general screening questions should be ordered 1-10.',
            'is_core': 'Core questions are protected from deletion and deactivation.',
            'core_order': 'Core questions must use exactly one order from 1 to 10.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        instance = getattr(self, 'instance', None)
        if not instance or not instance.pk:
            self.fields['question_type'].initial = 'likert_scale'
        if instance and instance.pk and instance.is_core:
            self.fields['is_core'].disabled = True
            self.fields['core_order'].disabled = True
        for field in self.fields.values():
            widget = field.widget

            if isinstance(
                widget,
                (forms.CheckboxInput, forms.RadioSelect, forms.HiddenInput)
            ):
                continue

            existing_class = widget.attrs.get('class', '')
            widget.attrs['class'] = f'{existing_class} form-control'.strip()

    def clean_question_text(self):
        question_text = (self.cleaned_data.get('question_text') or '').strip()
        if not question_text:
            raise forms.ValidationError('Question text is required.')
        return question_text

    def clean(self):
        cleaned_data = super().clean()
        track_number = cleaned_data.get('track_number')
        is_core = cleaned_data.get('is_core')
        core_order = cleaned_data.get('core_order')
        
        # Additional Question check
        instance = getattr(self, 'instance', None)
        is_new = instance is None or instance.pk is None
        
        if is_new and track_number is not None and track_number <= 10:
             self.add_error('track_number', 'New questions must use an order number greater than 10.')

        if is_core:
            if core_order is None and track_number:
                cleaned_data['core_order'] = track_number
                core_order = track_number
            if core_order not in range(1, 11):
                self.add_error('core_order', 'Core assessment question order must be between 1 and 10.')
            elif track_number and track_number != core_order:
                self.add_error('track_number', 'Core question order and display order must match.')

        if track_number is not None and track_number < 1:
            self.add_error('track_number', 'Order number must be 1 or higher.')

        return cleaned_data


class AssessmentQuestionOptionForm(forms.Form):
    option_order = forms.IntegerField(min_value=1, required=False)
    option_text = forms.CharField(max_length=255, required=False)
    score = forms.DecimalField(max_digits=6, decimal_places=2, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['option_order'].widget.attrs.update({'class': 'form-control option-order-input', 'min': '1'})
        self.fields['option_text'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Never, Rarely, Sometimes...'})
        self.fields['score'].widget.attrs.update({'class': 'form-control', 'step': '0.01', 'placeholder': '0'})

    def clean(self):
        cleaned_data = super().clean()
        option_order = cleaned_data.get('option_order')
        option_text = (cleaned_data.get('option_text') or '').strip()
        score = cleaned_data.get('score')
        if option_text and score is None:
            raise forms.ValidationError('Score is required for every option.')
        if score is not None and not option_text:
            raise forms.ValidationError('Option text cannot be blank.')
        cleaned_data['option_text'] = option_text
        return cleaned_data


class CompleteSocialProfileForm(forms.Form):
    phone = forms.CharField(max_length=20, required=True)
    age = forms.IntegerField(min_value=13, max_value=120, required=True)
    gender = forms.ChoiceField(choices=User.GENDER_CHOICES, required=True)
    address = forms.CharField(max_length=255, required=False)

    def clean_phone(self):
        phone = (self.cleaned_data.get('phone') or '').strip()
        normalized = re.sub(r'[\s\-()+]', '', phone)
        if normalized.startswith('88') and len(normalized) == 13:
            normalized = normalized[2:]
        if not re.fullmatch(r'01[3-9]\d{8}', normalized):
            raise forms.ValidationError('Enter a valid Bangladesh mobile number.')
        return normalized
