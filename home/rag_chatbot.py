import hashlib
import html
import json
import logging
import math
import re
from pathlib import Path
import urllib.request as request
import urllib.error
import ssl
from urllib.parse import urlencode

from django.conf import settings
from django.db import transaction
from django.urls import reverse

from .models import (
    AssessmentQuestion,
    BlogPost,
    ChatMessage,
    ChatSession,
    ChatbotKnowledgeChunk,
    Doctor,
    DoctorPrimaryFocus,
    DoctorSchedule,
    DoctorSpecialization,
    EmergencyLog,
    HealthTaskTemplate,
)

logger = logging.getLogger(__name__)

CHATBOT_AI_ENABLED = getattr(settings, 'CHATBOT_AI_ENABLED', False)
CHATBOT_AI_PROVIDER = getattr(settings, 'CHATBOT_AI_PROVIDER', 'gemini')
GEMINI_API_KEY = getattr(settings, 'GEMINI_API_KEY', '')
GEMINI_MODEL = getattr(settings, 'GEMINI_MODEL', 'gemini-3.8-flash')
CHAT_TIMEOUT = getattr(settings, 'CHATBOT_TIMEOUT', 6)
OPENAI_COMPAT_API_KEY = getattr(settings, 'OPENAI_COMPAT_API_KEY', '')
OPENAI_COMPAT_BASE_URL = getattr(settings, 'OPENAI_COMPAT_BASE_URL', '')
OPENAI_COMPAT_MODEL = getattr(settings, 'OPENAI_COMPAT_MODEL', 'gemini-3.8-flash')
CHATBOT_MAX_MESSAGE_LENGTH = getattr(settings, 'CHATBOT_MAX_MESSAGE_LENGTH', 1000)
LOCAL_EMBED_DIM = 384
LOCAL_EMBED_MODEL_NAME = 'local-hash-embedding'
SYNC_INTERVAL_SECONDS = 30
MAX_USER_HISTORY_MESSAGES = 15
MAX_HISTORY_MESSAGES = MAX_USER_HISTORY_MESSAGES * 2
MAX_STORED_MESSAGES = MAX_HISTORY_MESSAGES
MAX_CONTEXT_CHARS = 2200

PLATFORM_SOURCE_TYPES = {
    'platform_static', 'platform_manual', 'template_page', 'blog_post',
    'doctor_profile', 'health_task_template', 'assessment_question',
    'doctor_specialization', 'doctor_primary_focus',
}
WELLNESS_SOURCE_TYPES = {'wellness_doc', 'safety_doc'}

VAGUE_HELP_FILLER_WORDS = {
    'i', 'me', 'my', 'need', 'want', 'please', 'pls', 'plz', 'can', 'could',
    'you', 'help', 'support', 'assist', 'assistance', 'some', 'a', 'little',
    'with', 'for', 'now', 'urgent', 'quick', 'really', 'just',
}

DOCTOR_ASSESSMENT_INTENT_TERMS = {
    'doctor', 'doctors', 'therapist', 'therapists', 'therapy', 'psychiatrist',
    'psychologist', 'counselor', 'counsellor', 'professional help',
    'appointment', 'appointments', 'booking', 'book', 'schedule', 'consultation',
    'consult', 'recommend doctor', 'suggest doctor', 'find doctor', 'doctor recommendation',
}


CRISIS_PATTERNS = [
    r'\bsuicid(?:e|al)\b',
    r'\bkill myself\b',
    r'\bself harm\b',
    r'\bend my life\b',
    r'\bwant to die\b',
    r"\bdon'?t want to live\b",
    r'\bself[-\s]?harm\b',
    r'\bhurt myself\b',
    r'\bharm myself\b',
    r'\bcut myself\b',
    r'\boverdose\b',
    r"\bcan'?t stay safe\b",
    r'\bextreme depression\b',
    r'\bviolent thoughts\b',
    r'\bhurt someone\b',
    r'\bkill someone\b',
]

MEDICAL_BREATHING_RED_FLAGS = [
    r"can'?t breathe",
    r"cannot breathe",
    r"severe difficulty breathing",
    r"severe trouble breathing",
    r"choking",
    r"fainting",
    r"severe chest pain",
    r"chest pain and difficulty breathing",
    r"unable to catch my breath",
    r"breathing is rapidly getting worse",
]

SIMPLE_GREETINGS = {
    'hi', 'hello', 'hey', 'hi there', 'hello there', 'good morning', 
    'good afternoon', 'good evening', 'salam', 'assalamu alaikum', 'assalamualaikum'
}


PLATFORM_KEYWORDS = {
    'appointment', 'appointments', 'book', 'booking', 'doctor', 'doctors',
    'therapist', 'therapy', 'dashboard', 'assessment', 'clinical', 'phq',
    'gad', 'blog', 'blogs', 'payment', 'prescription', 'task', 'tasks',
    'hotline', 'kaan pete roi', '9612-119911', 'center', 'centers', 'schedule', 'login', 'register',
    'platform', 'website', 'service', 'services', 'consultation', 'jitsi',
    'account', 'profile', 'patient', 'admin', 'video', 'room', 'prescriptions',
}

PLATFORM_SUBSTRINGS = set()

GENERAL_WELLNESS_KEYWORDS = {
    'anxiety', 'anxious', 'worry', 'worried', 'fear', 'stress', 'stressed',
    'depression', 'depressed', 'sad', 'low', 'mood', 'sleep', 'insomnia',
    'panic', 'overwhelmed', 'lonely', 'loneliness', 'mindfulness',
    'breathing', 'coping', 'relationship', 'work', 'burnout', 'grief',
    'grounding', 'exam', 'study', 'motivation', 'self-esteem', 'calm',
}

GENERAL_WELLNESS_SUBSTRINGS = {
    'panic', 'tension',
}

STOPWORDS = {
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'for', 'from',
    'how', 'i', 'in', 'is', 'it', 'me', 'my', 'of', 'on', 'or', 'the',
    'this', 'to', 'what', 'when', 'where', 'who', 'why', 'with', 'you',
    'your', 'do', 'does', 'can', 'could', 'should', 'would', 'am',
    'feel', 'feeling', 'felt', 'before', 'after', 'really', 'very', 'doing'
}

TOKEN_SYNONYMS = {
    'anxious': 'anxiety',
    'worried': 'worry',
    'worries': 'worry',
    'stressed': 'stress',
    'stressful': 'stress',
    'depressed': 'depression',
    'sadness': 'sad',
    'lonely': 'loneliness',
    'panicking': 'panic',
    'panicked': 'panic',
    'exams': 'exam',
    'tests': 'exam',
    'studying': 'study',
    'sleepless': 'sleep',
    'insomnia': 'sleep',
}

SYMPTOM_KEYWORDS = {
    'anxiety': {
        'en': ['anxiety', 'anxious', 'panic', 'panic attack', 'worry', 'fear', 'nervous'],
        'doctor_terms': ['anxiety', 'panic', 'psychiatrist', 'therapist', 'counselor'],
    },
    'depression': {
        'en': ['depression', 'depressed', 'sad', 'hopeless', 'empty', 'numb'],
        'doctor_terms': ['depression', 'mood', 'psychiatrist', 'therapist', 'counselor'],
    },
    'sleep': {
        'en': ['sleep', 'insomnia', 'nightmare', 'cannot sleep', "can't sleep", 'cant sleep', 'sleepless'],
        'doctor_terms': ['sleep', 'insomnia', 'psychiatrist', 'therapist'],
    },
    'stress': {
        'en': ['stress', 'stressed', 'overwhelmed', 'burnout', 'pressure'],
        'doctor_terms': ['stress', 'burnout', 'counselor', 'therapist'],
    },
    'trauma': {
        'en': ['trauma', 'ptsd', 'flashback', 'abuse', 'assault'],
        'doctor_terms': ['trauma', 'ptsd', 'therapist', 'clinical psychologist'],
    },
    'addiction': {
        'en': ['addiction', 'alcohol', 'drug', 'substance', 'relapse'],
        'doctor_terms': ['addiction', 'substance', 'psychiatrist', 'counselor'],
    },
    'ocd': {
        'en': ['ocd', 'obsession', 'compulsion', 'intrusive thoughts'],
        'doctor_terms': ['ocd', 'obsessive', 'psychiatrist', 'therapist'],
    },
    'relationship': {
        'en': ['relationship', 'breakup', 'family', 'spouse', 'marriage'],
        'doctor_terms': ['relationship', 'family', 'therapist', 'counselor'],
    },
}


def normalize_chatbot_terms(message):
    if not message:
        return message
    text = message
    
    # 1) Non-fuzzy English normalizations
    replacements = {
        r'\bcant\b': "can't",
        r'\bdidnt\b': "didn't",
        r'\bdoesnt\b': "doesn't",
    }
    for pattern, rep in replacements.items():
        text = re.sub(pattern, rep, text, flags=re.IGNORECASE)

    # 2) Lightweight local edit-distance (Damerau-Levenshtein) algorithm
    def damerau_levenshtein(s1, s2):
        d = {}
        lenstr1 = len(s1)
        lenstr2 = len(s2)
        for i in range(-1, lenstr1 + 1):
            d[(i, -1)] = i + 1
        for j in range(-1, lenstr2 + 1):
            d[(-1, j)] = j + 1
        for i in range(lenstr1):
            for j in range(lenstr2):
                cost = 0 if s1[i] == s2[j] else 1
                d[(i, j)] = min(
                    d[(i - 1, j)] + 1,      # deletion
                    d[(i, j - 1)] + 1,      # insertion
                    d[(i - 1, j - 1)] + cost  # substitution
                )
                if i > 0 and j > 0 and s1[i] == s2[j - 1] and s1[i - 1] == s2[j]:
                    d[(i, j)] = min(d[(i, j)], d[(i - 2, j - 2)] + cost) # transposition
        return d[(lenstr1 - 1, lenstr2 - 1)]

    # 3) Controlled domain vocabulary
    # Word -> max allowed edit distance
    domain_vocab = {
        'breathing': 2,
        'breathe': 1,
        'anxiety': 2,
        'depression': 2,
        'suicide': 1,
        'suicidal': 2,
        'panic': 1,
        'stress': 1,
    }
    
    # Pre-protect legitimate words and chatbot vocabulary to prevent false corrections
    protected_words = {
        'manic', 'mania', 'repression', 'expression', 'oppression', 
        'breath', 'breaths', 'breather', 'hurt', 'harm', 'kill'
    }
    # Add domain target words to protected set
    protected_words.update(domain_vocab.keys())
    # Add symptom keywords to protected set
    for group in SYMPTOM_KEYWORDS.values():
        for term in group.get('en', []):
            if ' ' not in term:
                protected_words.add(term)

    words = re.findall(r'\b\w+\b', text)
    lower_text = text.lower()
    
    normalized_words = []
    
    for word in words:
        w_lower = word.lower()
        
        # If the word is already a valid/protected term, keep it unchanged
        if w_lower in protected_words:
            normalized_words.append(word)
            continue
            
        best_match = None
        best_distance = float('inf')
        matches_at_best = []

        for target, max_d in domain_vocab.items():
            # Quick length check optimization
            if abs(len(w_lower) - len(target)) > max_d:
                continue
                
            dist = damerau_levenshtein(w_lower, target)
            if dist <= max_d:
                if dist < best_distance:
                    best_distance = dist
                    matches_at_best = [target]
                elif dist == best_distance:
                    matches_at_best.append(target)
                    
        # Apply strict confidence rules
        # Only replace if there is exactly one clearly best candidate
        # AND it shares at least a reasonable prefix or length similarity
        if best_distance < float('inf') and len(matches_at_best) == 1:
            target = matches_at_best[0]
            # Additional structural similarity check to prevent manic->panic, expression->depression
            # For longer words, they must share at least a common starting letter or high character overlap.
            # We'll use a simple heuristic:
            # 1. Same starting letter OR
            # 2. Distance is very small relative to length (e.g., dist=1 for length 5+)
            # Also require length > 4 for most fuzzy matches unless it's a very specific case
            
            is_confident = False
            
            if len(w_lower) >= 4 and len(target) >= 4:
                # Stronger confidence check: must share starting letter AND have a good length ratio
                if w_lower[0] == target[0]:
                     is_confident = True
                elif best_distance == 1 and len(w_lower) >= 6:
                     # For longer words like 'repression' vs 'depression', distance is 1 but we protected them.
                     # But for 'braething' vs 'breathing' it starts with 'b', so it passes above.
                     # 'suicdal' vs 'suicidal' dist 1 len 7, starts with 's', passes above.
                     # If it doesn't start with same letter, only allow very long words with dist 1
                     is_confident = True
                 
            if is_confident:
                # Preserve original case if possible (simple capitalization)
                if word.istitle():
                    normalized_words.append(target.capitalize())
                elif word.isupper():
                    normalized_words.append(target.upper())
                else:
                    normalized_words.append(target)
            else:
                 normalized_words.append(word)
        else:
            normalized_words.append(word)

    # Reconstruct text preserving original whitespace and punctuation as much as possible
    # We do this by iterating over the original text and replacing matched words
    def replace_word(match):
        nonlocal current_word_index
        if current_word_index < len(normalized_words):
            replacement = normalized_words[current_word_index]
            current_word_index += 1
            return replacement
        return match.group(0)

    current_word_index = 0
    text = re.sub(r'\b\w+\b', replace_word, text)

    return text


def clean_incomplete_response(text, finish_reason):
    if not text:
        return ""
    reason = str(finish_reason).lower()
    
    # Check for explicit length/max_tokens truncation
    if reason in ('length', 'max_tokens'):
        match = re.search(r'(.*[.!?।])', text, flags=re.DOTALL)
        if match:
            return match.group(1).strip()
        else:
            return text.strip() if text else ""
            
    # Also handle the dangling text case even when finish_reason=stop
    # Only if it obviously ends with an incomplete fragment with no punctuation
    # e.g., "Sentence one. Sentence two. Are you in"
    # We apply a strict structural check: only remove if the last chunk is highly likely a dangling fragment
    if reason in ('stop', 'none') or not reason:
        if text and text[-1] not in '.!?।':
            # Identify if the trailing unpunctuated part is clearly a broken fragment rather than a complete sentence
            # We look at the last "sentence" (after the last punctuation).
            last_punc_idx = max(text.rfind('.'), text.rfind('?'), text.rfind('!'), text.rfind('।'))
            if last_punc_idx != -1:
                trailing_part = text[last_punc_idx+1:].strip()
                # If trailing part is very short (e.g., just 1-3 words) and ends abruptly, we might truncate.
                # However, for safety, we'll only truncate if it matches known highly suspicious dangling patterns.
                dangling_patterns = [
                    r'(?i)\bare\s+you\s+in\s*$',
                    r'(?i)\bwould\s+you\s+like\s+to\s*$',
                    r'(?i)\bif\s+this\s+happens\s+when\s*$',
                    r'(?i)\byou\s+may\s+want\s+to\s+consider\s*$'
                ]
                if any(re.search(p, trailing_part) for p in dangling_patterns):
                    match = re.search(r'(.*[.!?।])', text, flags=re.DOTALL)
                    if match:
                        return match.group(1).strip()
    
    return text


def is_crisis_query(text):
    lowered = text.lower()
    return any(re.search(pattern, lowered) for pattern in CRISIS_PATTERNS)


def is_medical_breathing_red_flag(text):
    lowered = text.lower()
    return any(re.search(pattern, lowered) for pattern in MEDICAL_BREATHING_RED_FLAGS)

def is_generic_medical_emergency(text):
    lowered = text.lower()
    GENERIC_MEDICAL_PATTERNS = [
        r'\bmedical emergency\b',
        r'\bneed emergency medical help\b',
        r'\bneed urgent medical help\b',
        r'\bneed immediate medical help\b',
        r'\bemergency medical assistance\b'
    ]
    return any(re.search(pattern, lowered) for pattern in GENERIC_MEDICAL_PATTERNS)

def detect_crisis_terms(text):
    lowered = text.lower()
    crisis_terms = [pattern for pattern in CRISIS_PATTERNS if re.search(pattern, lowered)]
    medical_terms = [pattern for pattern in MEDICAL_BREATHING_RED_FLAGS if re.search(pattern, lowered)]
    generic_medical_terms = [
        pattern for pattern in [
            r'\bmedical emergency\b',
            r'\bneed emergency medical help\b',
            r'\bneed urgent medical help\b',
            r'\bneed immediate medical help\b',
            r'\bemergency medical assistance\b'
        ] if re.search(pattern, lowered)
    ]
    return crisis_terms + medical_terms + generic_medical_terms


def _message_words(text):
    return re.findall(r'[a-z0-9]+', (text or '').lower())

def is_breathing_related_wellness(message):
    lowered = message.lower()
    
    # Exclude if they say breathing is fine/normal
    negative_phrases = [
        'breathing is normal', 'breathing is fine', 'don\'t have a breathing problem',
        'no breathing problem', 'breathing isn\'t the problem', 'breathing is not the problem',
        'my breathing is okay', 'breathing is okay'
    ]
    if any(phrase in lowered for phrase in negative_phrases):
        return False
        
    breathing_terms = [
        'breathing fast', 'breathing quickly', 'rapid breathing', 'breathing too fast',
        'short fast breaths', 'can\'t calm breathing', 'cannot calm my breathing',
        'hard to slow breathing', 'hard to slow my breathing', 'breathing gets faster',
        'hyperventilating',
        'breathing problem', 'breathing problems', 'problem with breathing',
        'breathing issue', 'breathing issues', 'issue with breathing',
        'trouble breathing', 'trouble with breathing', 'difficulty with breathing',
        'having breathing problems', 'suffering from breathing problem',
        'i said breathing', 'i mean breathing', 'i meant breathing',
        'breathing, not sleep', 'was talking about breathing', 'talking about breathing'
    ]
    if any(term in lowered for term in breathing_terms):
        return True
    
    basic_breathing = ['breathing', 'breath', 'breathe']
    has_basic = any(term in lowered for term in basic_breathing)
    has_distress = any(term in lowered for term in ['panic', 'anxious', 'anxiety', 'stress', 'stressed', 'problem', 'issue', 'trouble', 'difficulty'])
    
    return has_basic and has_distress

def medical_breathing_response(language='en', doctors=None):
    return (
        'Severe or sudden difficulty breathing can require urgent medical attention. '
        'Please seek immediate medical care or go to the nearest emergency department, especially if you have severe chest pain, fainting, choking, bluish lips/face, or rapidly worsening breathing. '
        'Do not rely on the breathing exercise in this situation.'
    )


def generic_medical_response(language='en', doctors=None):
    return (
        'This may require urgent medical attention. Please seek immediate medical care or go to the nearest emergency department. '
        'If possible, ask someone nearby to assist you.'
    )


def normalize_simple_message(message):
    cleaned = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', ' ', message or '')
    cleaned = re.sub(r'\s+', ' ', cleaned).strip().lower()
    cleaned = re.sub(r'^[!?.,]+|[!?.,]+$', '', cleaned).strip()
    return cleaned

def is_greeting_only(message):
    normalized = normalize_simple_message(message)
    return normalized in SIMPLE_GREETINGS

def greeting_response(language='en'):
    return "Hello! I’m MindLift’s mental wellness support assistant. How can I support you today?"

def is_casual_conversation(message):
    normalized = normalize_simple_message(message)
    # Using small normalized patterns for common casual intents
    casual_patterns = [
        'what are you doing', 'how are you', 'how are you doing', 
        'who are you', 'what are you', 'what can you do', 
        'thanks', 'thank you', 'thank you so much', 'you re welcome', "you're welcome"
    ]
    # Simple direct match or check if normalized text starts with these 
    # (or equals them for short phrases like 'thanks')
    return any(normalized == pattern for pattern in casual_patterns) or \
           any(normalized.startswith(pattern) and len(normalized) < len(pattern) + 15 for pattern in casual_patterns)

def is_vague_help_request(message):
    words = _message_words(message)
    if not words:
        return False
    lowered = ' '.join(words)
    exact_vague_messages = {
        'help', 'help me', 'i need help', 'need help', 'please help',
        'can you help', 'can you help me', 'i need support', 'need support',
        'support', 'i need assistance', 'assist me', 'please support me',
    }
    if lowered in exact_vague_messages:
        return True
    has_help_word = bool({'help', 'support', 'assist', 'assistance'} & set(words))
    meaningful_words = set(words) - VAGUE_HELP_FILLER_WORDS
    return has_help_word and len(words) <= 7 and not meaningful_words


def vague_help_response(language='en'):
    return (
        "I'm here with you. What kind of help do you need—using the platform, completing the assessment, "
        "booking an appointment, stress/anxiety support, or urgent help? "
        "If you are in immediate danger, contact Kaan Pete Roi helpline at +880 9612-119911 or go to the nearest emergency department now."
    )


def has_doctor_or_booking_intent(message):
    lowered = (message or '').lower()
    if any(term in lowered for term in ['account', 'register', 'registration', 'signup', 'sign up', 'login', 'log in', 'password', 'consultation room', 'jitsi', 'video room']):
        return False
    return any(term in lowered for term in DOCTOR_ASSESSMENT_INTENT_TERMS)


def assessment_guidance_text(language='en', emergency=False):
    if emergency:
        return 'After you are safe, completing the platform assessment questionnaire can help guide you toward suitable doctor or therapist options.'
    return 'To find suitable doctor or therapist options, please complete the assessment questionnaire first. Your answers help the platform understand your needs and guide you toward more relevant support.'


def assessment_first_response(message='', language='en'):
    base = assessment_guidance_text(language)
    lowered = (message or '').lower()
    booking_terms = ['book', 'booking', 'appointment', 'schedule', 'consultation']
    if any(term in lowered for term in booking_terms):
        return f'{base} After completing it, go to the Doctors/appointment section, choose an available time, and continue with booking.'
    return base


def is_breathing_tool_request(message):
    lowered = normalize_simple_message(message)
    exact_phrases = {
        'breathing exercise', 'where is the breathing exercise', 
        'show me the breathing exercise', 'open the breathing exercise',
        'start breathing exercise', 'start the breathing exercise',
        'find the breathing exercise', 'where is the breathing section',
        'breathing tool', 'guided breathing', 'guided breathing exercise'
    }
    if lowered in exact_phrases:
        return True
        
    action_words = ['where', 'find', 'show', 'open', 'start', 'use']
    tool_nouns = ['breathing exercise', 'breathing tool', 'breathing section']
    
    has_action = any(re.search(rf'\b{word}\b', lowered) for word in action_words)
    has_noun = any(noun in lowered for noun in tool_nouns)
    
    return has_action and has_noun


def breathing_tool_response(language='en'):
    return (
        'You can use the Breathing Exercise section on this Emergency Support page. ' 
        'Scroll down to the Breathing Exercise section and click “Start Exercise.” ' 
        'It will guide you through slow breathing to help calm your body and mind.'
    )


def professional_support_note(language='en'):
    return 'If this feels severe, keeps happening, or affects daily life, complete the assessment questionnaire and consider professional support.'


def crisis_response(language='en', doctors=None):
    doctor_text = assessment_guidance_text(language, emergency=True)
    return (
        "I'm really glad you told me. This sounds urgent, and your safety matters most right now. "
        "If you might hurt yourself, feel unable to stay safe, or this is a medical emergency, please call emergency services now or go to the nearest emergency room. "
        "You can also contact Kaan Pete Roi helpline at +880 9612-119911. "
        "If possible, move away from anything you could use to harm yourself and contact a trusted person to stay with you while you get help. "
        f'{doctor_text}'
    )


def classify_query(message):
    base_category = classify_query_without_retrieval(message)
    if base_category == 'platform_specific':
        return base_category

    words = set(tokenize(message))
    lowered = message.lower()
    if words & GENERAL_WELLNESS_KEYWORDS or any(term in lowered or term in message for term in GENERAL_WELLNESS_SUBSTRINGS):
        return 'general_wellness'

    top_platform_context = retrieve_context(
        message, top_k=1, minimum_score=0.24, source_types=PLATFORM_SOURCE_TYPES
    )
    if top_platform_context:
        return 'platform_specific'

    top_wellness_context = retrieve_context(
        message, top_k=1, minimum_score=0.04, source_types=WELLNESS_SOURCE_TYPES
    )
    if top_wellness_context:
        return 'general_wellness'

    return 'general_wellness'


def classify_query_without_retrieval(message):
    lowered = message.lower()
    words = set(re.findall(r'[a-z0-9]+', lowered))
    if words & PLATFORM_KEYWORDS or any(term in message for term in PLATFORM_SUBSTRINGS):
        return 'platform_specific'
    return 'general_wellness'


def retrieve_context(query, top_k=4, minimum_score=0.18, source_types=None):
    query_embedding, embedding_model = embed_text(query)
    query_tokens = set(tokenize(query))
    queryset = ChatbotKnowledgeChunk.objects.exclude(embedding=[])
    if source_types:
        queryset = queryset.filter(source_type__in=source_types)
    scored = []
    for chunk in queryset:
        vector_score = cosine_similarity(query_embedding, chunk.embedding)
        lexical_score = lexical_similarity(query_tokens, f"{chunk.title} {chunk.content}")
        if embedding_model == 'local-hash-embedding':
            if lexical_score == 0 and vector_score < 0.35:
                continue
            score = (lexical_score * 0.85) + (vector_score * 0.15)
        else:
            score = (vector_score * 0.75) + (lexical_score * 0.25)
        if score >= minimum_score:
            scored.append((score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)

    # RAG retrieval debug logging for presentation/testing
    retrieved_chunks = [
        {
            'score': round(score, 4),
            'title': chunk.title,
            'url': chunk.url,
        }
        for score, chunk in scored[:top_k]
    ]

    print("===== RAG RETRIEVAL DEBUG =====")
    print("Retrieved chunks:", len(retrieved_chunks))
    for index, item in enumerate(retrieved_chunks, 1):
        print(f"Chunk {index}:")
        print("Title:", item['title'])
        print("Score:", item['score'])
        print("URL:", item['url'])
        print("------------------------------")
    print("================================")

    return [
        {
            'score': round(score, 4),
            'title': chunk.title,
            'url': chunk.url,
            'content': chunk.content,
            'source_type': chunk.source_type,
        }
        for score, chunk in scored[:top_k]
    ]


def generate_platform_response(message, contexts, history=None, language='en', doctors=None):
    if should_use_direct_platform_answer(message):
        return platform_context_fallback(message, contexts, language, doctors)

    context_text = '\n\n'.join(
        f"Source: {context['title'] or context['source_type']} ({context['url'] or 'internal'})\n{context['content']}"
        for context in contexts
    )
    system_prompt = build_system_prompt(language, platform_mode=True)
    user_prompt = (
        f"Recent conversation:\n{format_history(history or [])}\n\n"
        f"Platform context:\n{context_text[:MAX_CONTEXT_CHARS]}\n\n"
        "Assessment-first rule: If the user wants doctor, therapist, appointment, booking, consultation, or professional support guidance, tell them to complete the assessment questionnaire first. Do not list doctor names directly.\n\n"
        f"User question: {message}"
    )
    response = ai_chat(system_prompt, user_prompt)
    return compact_response(response) or platform_context_fallback(message, contexts, language, doctors)


def should_use_direct_platform_answer(message):
    lowered = message.lower()
    direct_terms = [
        'account', 'register', 'registration', 'signup', 'sign up', 'login', 'log in', 'password',
        'appointment', 'appointments', 'book', 'booking', 'schedule',
        'service', 'services', 'offer', 'offers',
        'assessment', 'phq', 'gad', 'screening',
        'hotline', 'emergency', 'crisis', 'center',
        'recommendation', 'recommendations', 'consultation', 'jitsi',
        'room', 'video', 'payment', 'demo', 'prescription', 'task',
        'tasks', 'daily', 'dashboard', 'dashboards',
    ]
    return any(term in lowered for term in direct_terms) or (
        'doctor' in lowered and 'recommend' in lowered
    )


def build_system_prompt(language='en', platform_mode=False):
    language_rule = "Reply only in English."
    source_rule = (
        "You are MindLift’s AI mental health support assistant. "
        "Use only the provided platform context for platform-specific facts. "
        if platform_mode
        else "You are MindLift’s AI mental health support assistant. "
    )
    return (
        f"{source_rule}"
        "Your personality is calm, caring, professional, emotionally supportive, and friendly. "
        "You are not a licensed doctor and must not claim to diagnose, prescribe medicine, or replace therapy. "
        "Use recent conversation context so the user does not need to repeat themselves. "
        "Answer the CURRENT user message first. Retrieved context supports the answer but must not redefine the user's current topic. If the current message is clearly about breathing, do not switch the answer to sleep, depression, or another unrelated topic. "
        "For mental health topics, validate feelings, ask one gentle follow-up when useful, and suggest professional support when symptoms are persistent, severe, or impairing daily life. "
        "If the user asks for a doctor, therapist, appointment, booking, consultation, or professional support, instruct them to complete the assessment questionnaire first instead of listing doctor names. "
        "For crisis, self-harm, suicide, violence, or medical emergency, prioritize immediate safety and Kaan Pete Roi helpline at +880 9612-119911. "
        "Do not provide harmful instructions, methods, medication dosages, or dangerous medical advice. "
        "Keep responses compact: 3 to 6 short sentences. "
        "Never reveal API keys, environment variables, stack traces, or server errors. "
        f"{language_rule}"
    )


def has_tried_and_failed_breathing(history_text, current_message):
    # Temporarily normalize the current message and history to detect breathing reliably
    lowered_msg = normalize_chatbot_terms(current_message).lower()
    
    failure_terms = [
        'tried breathing', 'tried deep breathing', 'tried the breathing exercise', 
        'breathing didn\'t help', 'breathing did not help', 
        'deep breathing doesn\'t help', 'deep breathing does not help', 
        'breathing exercise is not helping', 'breathing made it worse', 
        'already tried the breathing exercise'
    ]
    has_failure = any(term in lowered_msg for term in failure_terms)
    
    if has_failure:
        return True
        
    # Check narrow follow-up case (previous user message + current failure message)
    short_failure_terms = [
        "didn't help", "did not help", "doesn't help", "does not help",
        "not helping", "not working", "made it worse", "made me feel worse", "tried that"
    ]
    has_short_failure = any(term in lowered_msg for term in short_failure_terms)
    
    if has_short_failure:
        # Extract all user messages to find the IMMEDIATELY previous one
        user_messages = re.findall(
            r'^user:\s*(.+)$',
            history_text.lower(),
            flags=re.MULTILINE | re.IGNORECASE
        )
        if user_messages:
            prev_user_msg_raw = user_messages[-1]
            prev_user_msg = normalize_chatbot_terms(prev_user_msg_raw).lower()
            if any(term in prev_user_msg for term in ['breathing', 'breath', 'breathe']):
                return True
                
    return False

def generate_general_response(message, history=None, language='en', doctors=None, contexts=None):
    contexts = contexts if contexts is not None else retrieve_wellness_context(message)
    context_text = format_contexts_for_prompt(contexts)
    system_prompt = build_system_prompt(language)
    history_text_for_failure = format_history(history or [])
    user_prompt = (
        f"Recent conversation:\n{history_text_for_failure}\n\n"
        f"Curated wellness context:\n{context_text or 'No matching curated wellness document was found.'}\n\n"
        "Assessment-first rule: Do not list doctor names. If the user wants doctor/therapist/appointment guidance, tell them to complete the assessment questionnaire first so the platform can guide them toward suitable support.\n\n"
        f"User message: {message}"
    )
    response = compact_response(ai_chat(system_prompt, user_prompt))
    if response and not is_low_quality_reply(response):
        if is_breathing_related_wellness(message) and not is_breathing_tool_request(message) and not has_tried_and_failed_breathing(history_text_for_failure, message):
            response += ' ' + get_breathing_cta(language)
        return response
    
    fallback_response = wellness_context_fallback(message, contexts, language, doctors)
    if is_breathing_related_wellness(message) and not is_breathing_tool_request(message) and not has_tried_and_failed_breathing(history_text_for_failure, message):
        fallback_response += ' ' + get_breathing_cta(language)
    return fallback_response

def get_breathing_cta(language='en'):
    return 'You can also use the guided Quick Breathing Exercise available on this page. Scroll down to the Breathing Exercise section and select “Start Exercise” if you would prefer guided pacing.'


def retrieve_wellness_context(message, top_k=4):
    contexts = retrieve_context(
        message,
        top_k=top_k,
        minimum_score=0.04,
        source_types=WELLNESS_SOURCE_TYPES,
    )
    
    if is_breathing_related_wellness(message):
        def breathing_score(chunk):
            score = chunk['score']
            title = (chunk.get('title') or '').lower()
            content = (chunk.get('content') or '').lower()
            combined = f"{title} {content}"
            # Give a massive boost to actual breathing exercise / panic content
            if 'slow breathing exercises' in title or 'panic' in title:
                score += 10.0
            elif 'breath' in combined or 'panic' in combined or 'anxi' in combined or 'grounding' in combined:
                score += 5.0
            # Heavily penalize pure sleep content
            if 'sleep' in combined and 'breath' not in combined:
                score -= 10.0
            elif 'sleep' in title:
                score -= 5.0
            return score
        contexts.sort(key=breathing_score, reverse=True)
        
    return contexts


def format_contexts_for_prompt(contexts):
    if not contexts:
        return ''
    parts = []
    for context in contexts:
        title = context.get('title') or context.get('source_type') or 'Knowledge source'
        url = context.get('url') or 'local curated document'
        parts.append(f"Source: {title} ({url})\n{context.get('content', '')}")
    return '\n\n'.join(parts)[:MAX_CONTEXT_CHARS]


def chatbot_reply(message, user=None, session_id=None, django_session_key=''):
    original_message = message
    message = sanitize_message(message)
    normalized_message = normalize_chatbot_terms(message)
    language = detect_language(normalized_message)
    chat_session = get_or_create_chat_session(session_id, user, django_session_key, language)
    history = get_recent_history(chat_session)
    history_text = ' '.join(
        [normalized_message] + [item.content for item in history if item.role == 'user']
    )
    crisis = is_crisis_query(normalized_message)
    medical_breathing_red_flag = is_medical_breathing_red_flag(normalized_message)
    generic_medical_emergency = is_generic_medical_emergency(normalized_message)
    medical = medical_breathing_red_flag or generic_medical_emergency
    is_emergency = crisis or medical
    
    greeting = is_greeting_only(normalized_message)
    casual_conversation = (not is_emergency) and (not greeting) and is_casual_conversation(normalized_message)
    vague_help = (not is_emergency) and (not greeting) and (not casual_conversation) and is_vague_help_request(normalized_message)
    breathing_tool_request = (not is_emergency) and (not greeting) and (not casual_conversation) and (not vague_help) and is_breathing_tool_request(normalized_message)
    doctor_or_booking_intent = (not is_emergency) and (not greeting) and (not casual_conversation) and (not vague_help) and (not breathing_tool_request) and has_doctor_or_booking_intent(normalized_message)
    symptoms = extract_symptoms_from_history(history_text)
    recommended_doctors = recommend_doctors_for_symptoms(symptoms, crisis=is_emergency, limit=3) if is_emergency else []
    
    if is_emergency:
        category = 'crisis'
    elif greeting:
        category = 'greeting'
    elif casual_conversation:
        category = 'casual'
    elif breathing_tool_request:
        category = 'platform_specific'
    elif vague_help:
        category = 'clarification'
    elif doctor_or_booking_intent:
        category = 'platform_specific'
    else:
        category = classify_query(normalized_message)
    contexts = []
    used_rag = False

    if not is_duplicate_recent_user_message(chat_session, original_message):
        ChatMessage.objects.create(
            session=chat_session,
            role='user',
            content=original_message,
            category=category,
            metadata={'language': language, 'symptoms': symptoms},
        )

    if medical and crisis:
        response = f"{crisis_response(language, recommended_doctors)} {medical_breathing_response(language, recommended_doctors) if medical_breathing_red_flag else generic_medical_response(language, recommended_doctors)}"
        EmergencyLog.objects.create(
            session=chat_session,
            user=user if getattr(user, 'is_authenticated', False) else None,
            message=f'[redacted combined emergency message, length={len(original_message)}]',
            detected_terms=detect_crisis_terms(normalized_message),
            risk_level='critical',
            recommended_action='Contact Kaan Pete Roi helpline at +880 9612-119911 or go to nearest emergency department immediately.',
        )
    elif medical:
        response = medical_breathing_response(language, recommended_doctors) if medical_breathing_red_flag else generic_medical_response(language, recommended_doctors)
        EmergencyLog.objects.create(
            session=chat_session,
            user=user if getattr(user, 'is_authenticated', False) else None,
            message=f'[redacted medical emergency message, length={len(original_message)}]',
            detected_terms=detect_crisis_terms(normalized_message),
            risk_level='critical',
            recommended_action='Seek immediate medical care or go to nearest emergency department.',
        )
    elif crisis:
        response = crisis_response(language, recommended_doctors)
        EmergencyLog.objects.create(
            session=chat_session,
            user=user if getattr(user, 'is_authenticated', False) else None,
            message=f'[redacted crisis message, length={len(original_message)}]',
            detected_terms=detect_crisis_terms(normalized_message),
            risk_level='critical',
            recommended_action='Contact Kaan Pete Roi helpline at +880 9612-119911 or go to the nearest emergency department.',
        )
    elif greeting:
        response = greeting_response(language)
    elif casual_conversation:
        # Route to Gemini directly without RAG
        system_prompt = build_system_prompt(language)
        user_prompt = f"Recent conversation:\n{format_history(history or [])}\n\nUser message: {message}\n\nThis is a casual conversation. Keep your reply natural, conversational, very short, and bounded to your role as MindLift's mental wellness support assistant. Do not give wellness advice or recommend doctors unless asked."
        ai_resp = ai_chat(system_prompt, user_prompt)
        response = compact_response(ai_resp) or f"I'm MindLift's mental wellness support assistant. I'm here if you'd like to talk or need help using MindLift."
    elif vague_help:
        response = vague_help_response(language)
    elif breathing_tool_request:
        response = breathing_tool_response(language)
    elif doctor_or_booking_intent:
        response = assessment_first_response(normalized_message, language)
    elif category == 'platform_specific':
        try:
            contexts = retrieve_context(normalized_message)
        except Exception as exc:
            logger.warning('Chatbot knowledge lookup unavailable: %s', exc)
            contexts = []
        used_rag = bool(contexts)
        if contexts:
            response = generate_platform_response(normalized_message, contexts, history, language, recommended_doctors)
        else:
            response = platform_context_fallback(normalized_message, [], language, recommended_doctors)
    else:
        try:
            contexts = retrieve_wellness_context(normalized_message)
        except Exception as exc:
            logger.warning('Wellness knowledge lookup unavailable: %s', exc)
            contexts = []
        used_rag = bool(contexts)
        response = generate_general_response(normalized_message, history, language, recommended_doctors, contexts)

    sources = [_source_payload(context) for context in contexts]
    ChatMessage.objects.create(
        session=chat_session,
        role='assistant',
        content=response,
        category=category,
        metadata={
            'language': language,
            'used_rag': used_rag,
            'doctors': serialize_doctors(recommended_doctors),
            'sources': sources,
        },
    )
    trim_chat_session_messages(chat_session)
    update_session_title(chat_session, original_message, language)
    return {
        'response': response,
        'category': category,
        'used_rag': used_rag,
        'session_id': str(chat_session.id),
        'language': language,
        'is_emergency': is_emergency,
        'doctors': serialize_doctors(recommended_doctors),
        'sources': sources,
    }


def safe_fallback_response(message, language='en', doctors=None):
    # Normalize the message for consistent fallback safety checks
    normalized_message = normalize_chatbot_terms(message)
    
    crisis = is_crisis_query(normalized_message)
    medical_breathing = is_medical_breathing_red_flag(normalized_message)
    generic_medical = is_generic_medical_emergency(normalized_message)
    medical = medical_breathing or generic_medical
    
    if crisis and medical:
        medical_resp = medical_breathing_response(language, doctors) if medical_breathing else generic_medical_response(language, doctors)
        return f"{crisis_response(language, doctors)} {medical_resp}"
    elif medical:
        return medical_breathing_response(language, doctors) if medical_breathing else generic_medical_response(language, doctors)
    elif crisis:
        return crisis_response(language, doctors)
    elif is_breathing_tool_request(normalized_message):
        return breathing_tool_response(language)

    lowered = normalized_message.lower()
    doctor_text = assessment_guidance_text(language) if has_doctor_or_booking_intent(normalized_message) else ''
    
    # Track if breathing context was matched so we can append CTA if needed
    matched_breathing_wellness = is_breathing_related_wellness(normalized_message)
    
    # NEW: Detect informational intent vs personal disclosure
    is_informational = is_informational_query(normalized_message)
    
    # Avoid repetitive CTA if they already tried breathing and it failed
    failed_breathing = False
    failure_terms = [
        'tried breathing', 'tried deep breathing', 'tried the breathing exercise', 
        'breathing didn\'t help', 'breathing did not help', 
        'deep breathing doesn\'t help', 'deep breathing does not help', 
        'breathing exercise is not helping', 'breathing made it worse', 
        'already tried the breathing exercise'
    ]
    if any(term in lowered for term in failure_terms):
        failed_breathing = True
        
    cta = ' ' + get_breathing_cta(language) if matched_breathing_wellness and not failed_breathing else ''

    if any(word in lowered for word in ['anxiety', 'panic', 'anxious']):
        return f"That sounds really uncomfortable. Try slowing your breathing for a moment: breathe in for 4 counts, then out for 6. If anxiety keeps interfering with daily life, completing the assessment questionnaire can help guide the next support step. {doctor_text}{cta}".strip()
    if any(word in lowered for word in ['sad', 'depressed', 'hopeless']):
        return f"I'm sorry you're feeling this heaviness. You do not have to sort it out alone. Consider reaching out to someone you trust, and if this has been lasting or worsening, completing the assessment questionnaire can help guide you toward suitable support. {doctor_text}".strip()
    if any(word in lowered for word in ['stress', 'overwhelmed', 'burnout']):
        return f"It makes sense to feel overloaded when too much is landing at once. Pick one small next step, pause anything non-urgent, and take a few slow breaths. Professional support can also help if stress is becoming hard to manage. {doctor_text}{cta}".strip()
    if any(term in lowered for term in ['sleep', 'insomnia', 'cannot sleep', 'cant sleep', "can't sleep"]):
        return f"Not being able to sleep can make everything feel harder. Try keeping the room dark and cool, put screens away for a bit, and do a few slow breaths. If sleep problems continue, completing the assessment questionnaire can help guide you toward suitable support. {doctor_text}".strip()
    
    if matched_breathing_wellness:
        return f"I hear that your breathing is getting fast, which often happens with anxiety. {cta}".strip()
        
    if is_informational:
        return "I couldn't find reliable information for that term. Please check the spelling or provide a little more detail."

    return f"I'm here with you. Tell me a little more about what's going on, and I'll do my best to support you. {doctor_text}".strip()


def platform_context_fallback(message, contexts, language='en', doctors=None):
    lowered = message.lower()
    if any(word in lowered for word in ['book', 'appointment', 'schedule']):
        return assessment_first_response(message, language)
    if any(word in lowered for word in ['account', 'login', 'register', 'registration', 'password', 'signup', 'sign up', 'log in']):
        return 'The public Register page creates Patient accounts. Doctor and Administrator accounts are created by an Admin through the Admin interface. After login, each user is directed to the appropriate role-based dashboard. For password or Google login trouble, follow the login page guidance or contact support/admin.'
    if any(word in lowered for word in ['service', 'services', 'offer', 'offers']):
        return (
            'The platform supports mental wellness care through professional consultations, mental health assessments, '
            'doctor discovery, appointment booking, published wellness blogs, prescriptions, daily health tasks, '
            'and emergency guidance that directs immediate danger to Kaan Pete Roi helpline at +880 9612-119911.'
        )
    if any(word in lowered for word in ['assessment', 'phq', 'gad', 'screening']):
        return (
            "MindLift's main assessment uses 10 required questions to understand the patient's current mental wellness needs and support doctor recommendations. "
            "The platform also includes separate PHQ-9 and GAD-7 clinical screening for depression and anxiety."
        )
    if any(word in lowered for word in ['hotline', 'emergency', 'crisis', 'center']):
        return (
            'For urgent support, use the emergency page and contact Kaan Pete Roi helpline at +880 9612-119911. '
            'If there is immediate danger or a medical emergency, contact local emergency services or go to the nearest emergency room.'
        )
    if any(word in lowered for word in ['recommendation', 'recommendations', 'doctor recommend']):
        return assessment_first_response(message, language)
    if any(word in lowered for word in ['consultation', 'jitsi', 'room', 'video']):
        return 'Video consultations use Jitsi with AJAX polling for live status. The room opens 10 minutes before schedule, and patients wait until the doctor starts or joins the session.'
    if any(word in lowered for word in ['payment', 'demo', 'pay']):
        return 'This project uses a demo payment booking flow. It does not charge real money, but it keeps the booking confirmation experience available for testing.'
    if any(word in lowered for word in ['prescription', 'task', 'tasks', 'daily']):
        return 'After a consultation, doctors can save prescriptions and assign daily tasks. Patients can view prescriptions and mark assigned tasks from their dashboard.'
    if any(word in lowered for word in ['dashboard', 'dashboards']):
        return 'The platform has role-based dashboards for patients, doctors, and admins. Patient dashboards show appointments, tasks, prescriptions, and assessment access.'

    if not contexts:
        return safe_fallback_response(message, language, doctors)

    best = contexts[0]
    answer = best['content'].strip()
    if len(answer) > 700:
        answer = answer[:700].rsplit(' ', 1)[0] + '...'
    prefix = 'Here is what I found in the platform information: '
    return compact_response(f'{prefix}{answer}')


def wellness_context_fallback(message, contexts, language='en', doctors=None):
    if is_crisis_query(message):
        return crisis_response(language, doctors)
    if is_breathing_tool_request(message):
        return breathing_tool_response(language)
    if not contexts:
        return safe_fallback_response(message, language, doctors)

    best = contexts[0]
    content = re.sub(r'\s+', ' ', best.get('content', '')).strip()
    
    suggested = ''
    if is_informational_query(message):
        suggested = (
            extract_doc_section(content, 'Summary') or 
            extract_doc_section(content, 'Definition') or 
            extract_doc_section(content, 'Overview')
        )
    
    if not suggested:
        suggested = extract_doc_section(content, 'Suggested response') or extract_doc_section(content, 'Quick support')
        
    if not suggested:
        suggested = content

    suggested = clean_suggested_text(strip_doc_metadata(suggested))
    if is_low_quality_reply(suggested):
        return safe_fallback_response(message, language, doctors)
    if len(suggested) > 520:
        suggested = suggested[:520].rsplit(' ', 1)[0] + '...'

    note = professional_support_note(language)
    assessment_note = f" {assessment_guidance_text(language)}" if has_doctor_or_booking_intent(message) else ''
    return compact_response(f"{suggested} {note}{assessment_note}")


def is_informational_query(message):
    lowered = message.lower().strip()
    patterns = [
        r'^what is \b',
        r'^what does \b.* mean',
        r'^define \b',
        r'^definition of \b',
        r'^explain \b'
    ]
    return any(re.search(p, lowered) for p in patterns)

def is_low_quality_reply(text):
    cleaned = re.sub(r'[^a-z0-9\s]', ' ', (text or '').lower())
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    if not cleaned:
        return True
    bad_replies = {
        'try', 'try this', 'okay', 'ok', 'sure', 'yes', 'no', 'i understand',
        'i hear you', 'this is not a diagnosis',
    }
    if cleaned in bad_replies:
        return True
    words = cleaned.split()
    return len(words) <= 2 and words[0] in {'try', 'okay', 'ok', 'sure'}


def clean_suggested_text(text):
    text = (text or '').strip()
    repeated_starts = [
        'A helpful next step is:',
        'One helpful next step is:',
        'One small step you can try is:',
        'A small first step could be:',
        'A small next step could be:',
        'Try this:',
    ]
    changed = True
    while changed:
        changed = False
        for phrase in repeated_starts:
            if text.lower().startswith(phrase.lower()):
                text = text[len(phrase):].strip(' :-')
                changed = True
    return text


def extract_doc_section(content, heading):
    pattern = rf'{re.escape(heading)}\s*:?\s*(.*?)(?:\s+[A-Z][A-Za-z ]{{2,}}\s*:|$)'
    match = re.search(pattern, content, flags=re.IGNORECASE)
    return match.group(1).strip() if match else ''


def strip_doc_metadata(text):
    text = re.sub(r'\b(Category|Sources?|Source URL|Last reviewed|Bot guidance|Safety note)\s*:[^\.]+\.?', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'\s+', ' ', text).strip(' -')
    return text


def ai_chat(
    system_prompt,
    user_prompt,
    *,
    compact=True,
    max_output_tokens=None,
    timeout=None,
    debug=True,
    raise_errors=False,
):
    if not getattr(settings, 'CHATBOT_AI_ENABLED', False):
        return ''
    provider = (getattr(settings, 'CHATBOT_AI_PROVIDER', 'gemini') or '').lower()
    if provider == 'gemini':
        return gemini_chat(system_prompt, user_prompt, compact=compact, max_output_tokens=max_output_tokens, timeout=timeout, raise_errors=raise_errors)
    if provider in ('openai_compatible', 'openai-compatible'):
        return openai_compatible_chat(system_prompt, user_prompt, compact=compact, max_output_tokens=max_output_tokens, timeout=timeout, debug=debug, raise_errors=raise_errors)
    logger.warning('Unsupported chatbot provider %s; using local fallback.', provider)
    return ''



def gemini_chat(system_prompt, user_prompt, compact=True, max_output_tokens=None, timeout=None, raise_errors=False):
    api_key = getattr(settings, 'GEMINI_API_KEY', '')
    model = getattr(settings, 'GEMINI_MODEL', 'gemini-3.8-flash')
    timeout_val = timeout if timeout is not None else getattr(settings, 'CHATBOT_TIMEOUT', 60)
    if not api_key:
        return ''

    url = (
        'https://generativelanguage.googleapis.com/v1beta/models/'
        f'{model}:generateContent?{urlencode({"key": api_key})}'
    )
    payload = {
        'systemInstruction': {'parts': [{'text': system_prompt}]},
        'contents': [{'role': 'user', 'parts': [{'text': user_prompt}]}],
        'generationConfig': {
            'temperature': 0.35,
        },
    }
    if max_output_tokens is not None:
        payload['generationConfig']['maxOutputTokens'] = max_output_tokens
    else:
        payload['generationConfig']['maxOutputTokens'] = 220
        
    req = request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with request.urlopen(req, timeout=timeout_val) as response:
            data = json.loads(response.read().decode('utf-8'))
        candidate = data.get('candidates', [{}])[0]
        parts = candidate.get('content', {}).get('parts', [])
        text = ' '.join(part.get('text', '') for part in parts).strip()
        finish_reason = candidate.get('finishReason')
        text = clean_incomplete_response(text, finish_reason)
        if compact:
            return compact_response(text)
        return text.strip()
    except Exception as exc:
        if raise_errors:
            raise
        logger.warning('Gemini chatbot unavailable; using local fallback: %s', exc)
        return ''



def openai_compatible_chat(system_prompt, user_prompt, compact=True, max_output_tokens=None, timeout=None, debug=True, raise_errors=False):
    api_key = getattr(settings, 'OPENAI_COMPAT_API_KEY', '')
    configured_url = getattr(settings, 'OPENAI_COMPAT_BASE_URL', '').rstrip('/')
    if configured_url.endswith('/chat/completions'):
        endpoint = configured_url
    else:
        endpoint = configured_url + '/chat/completions'
    model = getattr(settings, 'OPENAI_COMPAT_MODEL', 'gemini-3.8-flash')
    timeout_val = timeout if timeout is not None else getattr(settings, 'CHATBOT_TIMEOUT', 60)
    if not api_key or not endpoint:
        return ''
    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
        'temperature': 0.2,
    }
    if max_output_tokens is not None:
        payload['max_tokens'] = max_output_tokens
    else:
        payload['max_tokens'] = 1200
        
    payload_bytes = json.dumps(payload).encode('utf-8')
    if debug:
        print('===== GEMINI REQUEST DEBUG =====')
        print('Model:', model)
        print('Messages:', len(payload.get('messages', [])))
        print('Prompt characters:', len(system_prompt) + len(user_prompt))
        print('Payload bytes:', len(payload_bytes))
        print('Endpoint:', endpoint)
        print('================================')

    req = request.Request(
        endpoint,
        data=payload_bytes,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}',
            'Accept': 'application/json',
            'User-Agent': 'MindLift/1.0'
        },
        method='POST',
    )
    try:
        # Temporary compatibility for providers using a self-signed certificate.
        # Replace with normal SSL verification when the provider uses a trusted certificate.
        ssl_context = ssl._create_unverified_context()
        with request.urlopen(req, timeout=timeout_val, context=ssl_context) as response:
            data = json.loads(response.read().decode('utf-8'))

        if debug:
            print('===== GEMINI FULL RESPONSE DEBUG =====')
            try:
                print(json.dumps(data, indent=2)[:4000])
            except Exception:
                print(data)
            print('======================================')

        choices = data.get('choices', [])
        if debug and choices:
            print('Finish reason:', choices[0].get('finish_reason'))
            print('Usage:', data.get('usage'))

        content = data.get('choices', [{}])[0].get('message', {}).get('content', '')
        finish_reason = choices[0].get('finish_reason') if choices else None
        content = clean_incomplete_response(content, finish_reason)
        if debug:
            print('===== GEMINI RESPONSE DEBUG =====')
            print('Response characters:', len(content))
            print('Response content:', content)
            print('=================================')
        if compact:
            return compact_response(content)
        return content.strip()
    except urllib.error.HTTPError as exc:
        if raise_errors:
            error_body = exc.read().decode('utf-8') if exc.fp else ''
            print(f"HTTPError: {exc.code} - {exc.reason}\nBody: {error_body}")
            raise
        logger.warning('Gemini AI service unavailable; using local fallback: %s', exc)
        return ''
    except Exception as exc:
        if raise_errors:
            raise
        logger.warning('Gemini AI service unavailable; using local fallback: %s', exc)
        return ''


def compact_response(text):
    text = re.sub(r'\s+', ' ', (text or '')).strip()
    if not text:
        return ''
    diagnosis_disclaimer = 'This is not a diagnosis or a ' + 'replacement for therapy'
    text = text.replace(f'{diagnosis_disclaimer}.', '')
    text = text.replace(diagnosis_disclaimer, '')
    text = re.sub(r'\s+', ' ', text).strip()
    text = re.sub(r'^[,;:.!?\-]+\s*', '', text)
    text = re.sub(r'(?i)(api key|gemini_api_key|secret_key)\s*[:=]\s*\S+', '[hidden]', text)
    
    # We should NOT indiscriminately discard trailing unpunctuated sentences here.
    # clean_incomplete_response already removed high-confidence dangling fragments.
    # What's left is assumed to be valid text.

    sentences = re.split(r'(?<=[.!?।])\s+', text)
    compact = ' '.join(sentence for sentence in sentences[:6] if sentence).strip()
    
    max_chars = getattr(settings, 'CHATBOT_MAX_MESSAGE_LENGTH', 900)
    if len(compact) <= max_chars:
        return compact
    
    # If longer than limit, find the last complete sentence within limit
    truncated = compact[:max_chars]
    match = re.search(r'(.*[.!?।])', truncated, flags=re.DOTALL)
    if match:
        return match.group(1).strip()
    
    # If no sentence boundary in the truncated part, cut at word boundary
    word_boundary_truncated = re.sub(r'\s+\S*$', '...', truncated)
    if not word_boundary_truncated.endswith('...'):
        word_boundary_truncated += '...'
    return word_boundary_truncated.strip()


def sanitize_message(message):
    cleaned = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', ' ', message or '')
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    max_length = getattr(settings, 'CHATBOT_MAX_MESSAGE_LENGTH', CHATBOT_MAX_MESSAGE_LENGTH)
    return cleaned[:max_length]


def embed_text(text):
    return local_hash_embedding(text), LOCAL_EMBED_MODEL_NAME


def get_or_create_chat_session(session_id=None, user=None, django_session_key='', language='en'):
    session = None
    if session_id:
        try:
            candidate = ChatSession.objects.filter(pk=session_id).first()
        except (ValueError, TypeError):
            candidate = None
        if candidate:
            if getattr(user, 'is_authenticated', False):
                if candidate.user_id in {None, user.pk}:
                    session = candidate
            elif candidate.user_id is None and candidate.session_key == (django_session_key or ''):
                session = candidate

    if session is None:
        session = ChatSession.objects.create(
            user=user if getattr(user, 'is_authenticated', False) else None,
            session_key=django_session_key or '',
            language=language,
        )
    else:
        changed_fields = []
        if language and session.language != language:
            session.language = language
            changed_fields.append('language')
        if getattr(user, 'is_authenticated', False) and session.user_id != user.pk:
            session.user = user
            changed_fields.append('user')
        if django_session_key and session.session_key != django_session_key:
            session.session_key = django_session_key
            changed_fields.append('session_key')
        if changed_fields:
            session.save(update_fields=changed_fields + ['last_activity_at'])

    return session


def update_session_title(chat_session, message, language):
    if chat_session.title:
        return
    title = message[:80].strip()
    chat_session.title = title or 'New chat'
    chat_session.save(update_fields=['title', 'language', 'last_activity_at'])


def get_recent_history(chat_session, limit=MAX_HISTORY_MESSAGES):
    messages = list(chat_session.messages.order_by('-created_at')[:limit])
    return list(reversed(messages))

def is_duplicate_recent_user_message(chat_session, message, seconds=10):
    recent = chat_session.messages.filter(role='user').order_by('-created_at').first()
    if not recent or recent.content != message:
        return False
    age = (time_now() - recent.created_at).total_seconds()
    return age <= seconds

def trim_chat_session_messages(chat_session, max_messages=MAX_STORED_MESSAGES):
    extra_ids = list(
        chat_session.messages.order_by('-created_at').values_list('id', flat=True)[max_messages:]
    )
    if extra_ids:
        ChatMessage.objects.filter(id__in=extra_ids).delete()

def time_now():
    from django.utils import timezone
    return timezone.now()

def format_history(messages):
    if not messages:
        return "No previous messages."
    lines = []
    # Include both user and assistant messages for conversational context
    recent_messages = messages[-MAX_USER_HISTORY_MESSAGES:]
    for message in recent_messages:
        content = re.sub(r'\s+', ' ', message.content).strip()
        role = 'assistant' if message.role == 'assistant' else 'user'
        lines.append(f"{role}: {content[:450]}")
    return '\n'.join(lines)


def detect_language(text):
    return 'en'


def translate_static(text, language):
    return text


def extract_symptoms_from_history(history_or_text):
    if isinstance(history_or_text, str):
        text = history_or_text
    else:
        text = ' '.join(message.content for message in history_or_text if message.role == 'user')
    lowered = text.lower()
    symptoms = set()
    for symptom, config in SYMPTOM_KEYWORDS.items():
        if any(term in lowered for term in config['en']):
            symptoms.add(symptom)
    return sorted(symptoms)


def recommend_doctors_for_symptoms(symptoms, crisis=False, limit=3):
    if not symptoms and not crisis:
        return []

    doctors = Doctor.objects.filter(is_available=True).select_related('user').prefetch_related('specializations', 'primary_focuses')
    scored = []
    desired_terms = set()
    for symptom in symptoms:
        desired_terms.update(SYMPTOM_KEYWORDS.get(symptom, {}).get('doctor_terms', []))
    if crisis:
        desired_terms.update(['psychiatrist', 'emergency', 'crisis'])

    for doctor in doctors:
        searchable = ' '.join([
            doctor.name or '',
            doctor.specialty or '',
            doctor.primary_focus or '',
            doctor.qualification or '',
            doctor.bio or '',
            ' '.join(doctor.expertise_tags or []),
        ]).lower()
        score = 0
        matched_terms = []
        for term in desired_terms:
            if term and term.lower() in searchable:
                score += 4
                matched_terms.append(term)
        for symptom in symptoms:
            if symptom in searchable:
                score += 3
                matched_terms.append(symptom)
        if crisis and doctor.emergency_support:
            score += 8
            matched_terms.append('emergency support')
        if doctor.available_online:
            score += 1
        score += min(doctor.years_of_experience, 20) / 10
        score += min(doctor.availability_score, 5) / 2

        if score > 0:
            scored.append((score, doctor, sorted(set(matched_terms))))

    scored.sort(key=lambda item: item[0], reverse=True)

    # RAG retrieval debug logging for presentation/testing
    retrieved_chunks = [
        {
            'score': round(score, 4),
            'doctor_name': doctor.name or doctor.user.get_full_name() or doctor.user.username,
            'matched_terms': matched_terms,
        }
        for score, doctor, matched_terms in scored[:limit]
    ]

    print("===== RAG RETRIEVAL DEBUG =====")
    print("Retrieved chunks:", len(retrieved_chunks))
    for index, item in enumerate(retrieved_chunks, 1):
        print(f"Chunk {index}:")
        print("Doctor:", item['doctor_name'])
        print("Score:", item['score'])
        print("Matched terms:", item['matched_terms'])
        print("------------------------------")
    print("================================")

    return [
        {
            'id': doctor.pk,
            'name': doctor.name or doctor.user.get_full_name() or doctor.user.username,
            'specializations': doctor.specialization_labels,
            'primary_focuses': doctor.primary_focus_labels,
            'experience_years': doctor.years_of_experience,
            'available_online': doctor.available_online,
            'emergency_support': doctor.emergency_support,
            'consultation_fee': str(doctor.consultation_fee) if doctor.consultation_fee is not None else '',
            'profile_url': reverse('doctor_details', kwargs={'doctor_id': doctor.pk}),
            'score': round(score, 2),
            'matched_terms': matched_terms,
        }
        for score, doctor, matched_terms in scored[:limit]
    ]


def serialize_doctors(doctors):
    return doctors or []


def doctor_recommendation_text(doctors, language='en', emergency=False):
    # Keep this helper for older call sites, but do not expose direct doctor names in chatbot text.
    # The intended flow is assessment first, then doctor/therapist options from the platform.
    if not doctors and not emergency:
        return ''
    return assessment_guidance_text(language, emergency=emergency)


def get_chat_history(session_id, user=None, limit=50):
    session = ChatSession.objects.filter(pk=session_id).first()
    if not session:
        return None
    if session.user_id and getattr(user, 'is_authenticated', False) and session.user_id != user.pk:
        return None
    messages = session.messages.order_by('-created_at')[:limit]
    return {
        'session_id': str(session.id),
        'language': session.language,
        'messages': [
            {
                'role': message.role,
                'content': message.content,
                'category': message.category,
                'metadata': message.metadata,
                'created_at': message.created_at.isoformat(),
            }
            for message in reversed(list(messages))
        ],
    }


def detect_emergency_payload(message):
    normalized_message = normalize_chatbot_terms(message)
    language = detect_language(normalized_message)
    is_crisis = is_crisis_query(normalized_message)
    medical_breathing = is_medical_breathing_red_flag(normalized_message)
    generic_medical = is_generic_medical_emergency(normalized_message)
    is_medical = medical_breathing or generic_medical
    is_emergency = is_crisis or is_medical
    
    if is_crisis and is_medical:
        medical_resp = medical_breathing_response(language) if medical_breathing else generic_medical_response(language)
        response = f"{crisis_response(language)} {medical_resp}"
    elif is_medical:
        response = medical_breathing_response(language) if medical_breathing else generic_medical_response(language)
    elif is_crisis:
        response = crisis_response(language)
    else:
        response = translate_static("I'm here with you. What would you like to talk about?", language)
        
    return {
        'is_emergency': is_emergency,
        'risk_level': 'critical' if is_emergency else 'low',
        'language': language,
        'detected_terms': detect_crisis_terms(normalized_message) if is_emergency else [],
        'message': response,
    }


def ensure_knowledge_base_synced(force=False):
    if not force and ChatbotKnowledgeChunk.objects.exists():
        return {'created': 0, 'updated': 0, 'deleted': 0, 'unchanged': ChatbotKnowledgeChunk.objects.count()}
    return sync_knowledge_base()


@transaction.atomic
def sync_knowledge_base(source_filter=None):
    docs = collect_chatbot_documents()
    seen_keys = set()
    summary = {'created': 0, 'updated': 0, 'deleted': 0, 'unchanged': 0}

    for doc in docs:
        if source_filter and doc['source_type'] not in source_filter:
            continue
        chunks = chunk_text(doc['content'])
        for index, chunk in enumerate(chunks):
            seen_keys.add((doc['source_type'], doc['source_id'], index))
            embedding_input = f"{doc['title']}\n{chunk}"
            content_hash = hashlib.sha256(embedding_input.encode('utf-8')).hexdigest()
            existing = ChatbotKnowledgeChunk.objects.filter(
                source_type=doc['source_type'],
                source_id=doc['source_id'],
                chunk_index=index,
            ).first()
            if (
                existing
                and existing.content_hash == content_hash
                and existing.embedding_model == LOCAL_EMBED_MODEL_NAME
            ):
                summary['unchanged'] += 1
                continue
            embedding, embedding_model = embed_text(embedding_input)
            _, created = ChatbotKnowledgeChunk.objects.update_or_create(
                source_type=doc['source_type'],
                source_id=doc['source_id'],
                chunk_index=index,
                defaults={
                    'title': doc['title'][:255],
                    'url': doc.get('url', '')[:500],
                    'content': chunk,
                    'content_hash': content_hash,
                    'embedding': embedding,
                    'embedding_model': embedding_model,
                },
            )
            if created:
                summary['created'] += 1
            else:
                summary['updated'] += 1

    if not source_filter:
        for chunk in ChatbotKnowledgeChunk.objects.all():
            key = (chunk.source_type, chunk.source_id, chunk.chunk_index)
            if key not in seen_keys:
                chunk.delete()
                summary['deleted'] += 1

    return summary


def collect_chatbot_documents():
    docs = collect_platform_documents()
    docs.extend(collect_curated_knowledge_documents())
    return docs


def collect_platform_documents():
    docs = [
        {
            'source_type': 'platform_static',
            'source_id': 'emergency_resources',
            'title': 'Emergency Support Resources',
            'url': '/emergency/',
            'content': (
                "Emergency Mental Health Support. AI Emergency Support is available on the emergency page. "
                "Kaan Pete Roi helpline is available at +880 9612-119911. Crisis steps include stop, stay safe, think again, talk to someone, take care of your body, get help, and make a plan. "
                "Users can call the helpline, find a therapist, visit centers, and use the 3-3-3 breathing exercise."
            ),
        },
        {
            'source_type': 'platform_static',
            'source_id': 'appointments',
            'title': 'Appointments and Doctors',
            'url': '/patient/doctors/',
            'content': (
                "Patients can browse doctors, view doctor profiles, book appointments, choose consultation types, and manage appointments from the patient dashboard. "
                "Doctors have specializations, primary focus areas, schedules, consultation fees, online availability, and emergency support status."
            ),
        },
        {
            'source_type': 'platform_static',
            'source_id': 'consultation_room',
            'title': 'Online Consultation Room',
            'url': '/patient/appointments/',
            'content': (
                "Video consultations use a Jitsi room inside a normal Django page. "
                "The room uses AJAX polling for live status, opens 10 minutes before the scheduled time, allows patients to wait until the doctor joins or starts, and limits rejoining to 3 attempts per participant. "
                "If the doctor leaves after the session starts and does not return within 3 minutes, the consultation can be completed automatically. "
                "If nobody joins, the room remains available for 60 minutes from the scheduled start time."
            ),
        },
        {
            'source_type': 'platform_static',
            'source_id': 'assessments',
            'title': 'Mental Health Assessments',
            'url': '/patient/clinical-assessment/',
            'content': (
                "The platform includes PHQ-9 and GAD-7 clinical assessments for depression and anxiety screening. "
                "Assessment results can recommend doctors and identify emergency risk when responses indicate possible self-harm."
            ),
        },
        {
            'source_type': 'platform_static',
            'source_id': 'core_assessment_and_recommendations',
            'title': 'Core Assessment and Doctor Recommendations',
            'url': '/patient/assessment/',
            'content': (
                "The main MindLift mental health assessment has 10 required Likert-scale questions that help evaluate the patient's current mental wellness needs and support severity analysis and doctor recommendations. "
                "Dynamic follow-up questions remain separate from the main 10-question scoring flow. "
                "Doctor recommendations use assessment signals, condition focus, specialties, availability, and doctor profile matching."
            ),
        },
        {
            'source_type': 'platform_static',
            'source_id': 'demo_payment',
            'title': 'Demo Payment Flow',
            'url': '/patient/appointments/',
            'content': (
                "The booking payment flow is a demo flow for the university project. "
                "It does not charge real money and uses configured test verification to confirm bookings."
            ),
        },
        {
            'source_type': 'platform_static',
            'source_id': 'prescriptions_daily_tasks_dashboards',
            'title': 'Prescriptions, Daily Tasks, and Dashboards',
            'url': '/patient/dashboard/',
            'content': (
                "Doctors can save consultation notes, prescriptions, and daily health tasks after consultations. "
                "Patients can view prescriptions and complete daily tasks from the patient dashboard. "
                "The platform has role-based dashboards for patients, doctors, and admins."
            ),
        },
        {
            'source_type': 'platform_static',
            'source_id': 'accounts_and_login',
            'title': 'Accounts, Login, and Dashboards',
            'url': '/login/',
            'content': (
                "The public Register page creates Patient accounts. "
                "Doctor and Administrator accounts are created by an Admin through the Admin interface. "
                "After login, each user is directed to the appropriate role-based dashboard. "
                "Google OAuth can be configured by environment variables, and support/admin can help with account access issues."
            ),
        },
    ]
    docs.extend(collect_template_documents())
    docs.extend(collect_database_documents())
    return [doc for doc in docs if doc.get('content', '').strip()]


def collect_curated_knowledge_documents():
    knowledge_dir = Path(settings.BASE_DIR) / 'chatbot_knowledge'
    docs = []
    if not knowledge_dir.exists():
        return docs

    for markdown_path in sorted(knowledge_dir.rglob('*.md')):
        raw = markdown_path.read_text(encoding='utf-8', errors='ignore')
        content = clean_markdown_text(raw)
        if not content:
            continue
        relative = markdown_path.relative_to(knowledge_dir)
        source_type = source_type_for_knowledge_path(relative)
        metadata = extract_markdown_metadata(raw)
        docs.append({
            'source_type': source_type,
            'source_id': str(relative).replace('\\', '/'),
            'title': metadata.get('title') or markdown_path.stem.replace('_', ' ').title(),
            'url': metadata.get('source_url', ''),
            'content': content,
        })
    return docs


def source_type_for_knowledge_path(relative_path):
    first_part = relative_path.parts[0].lower() if relative_path.parts else ''
    if first_part == 'wellness':
        return 'wellness_doc'
    if first_part == 'safety':
        return 'safety_doc'
    if first_part == 'platform':
        return 'platform_manual'
    return 'wellness_doc'


def extract_markdown_metadata(raw):
    metadata = {}
    lines = raw.splitlines()
    for line in lines[:20]:
        stripped = line.strip()
        if stripped.startswith('#') and 'title' not in metadata:
            metadata['title'] = stripped.lstrip('#').strip()
            continue
        if ':' not in stripped:
            continue
        key, value = stripped.split(':', 1)
        normalized = key.strip().lower().replace(' ', '_')
        if normalized in {'title', 'source', 'source_url', 'category', 'last_reviewed'}:
            metadata[normalized] = value.strip()
    return metadata


def clean_markdown_text(raw):
    text = re.sub(r'```[\s\S]*?```', ' ', raw)
    text = re.sub(r'`([^`]+)`', r'\1', text)
    text = re.sub(r'^\s*#{1,6}\s*', '', text, flags=re.MULTILINE)
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1', text)
    text = re.sub(r'^\s*[-*+]\s+', '', text, flags=re.MULTILINE)
    text = html.unescape(text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def collect_template_documents():
    template_dir = Path(settings.BASE_DIR) / 'home' / 'templates' / 'home'
    docs = []
    for template_path in template_dir.glob('*.html'):
        raw = template_path.read_text(encoding='utf-8', errors='ignore')
        text = extract_template_text(raw)
        if not text:
            continue
        source_id = f"{template_path.stem}:{int(template_path.stat().st_mtime)}"
        docs.append({
            'source_type': 'template_page',
            'source_id': source_id,
            'title': f"{template_path.stem.replace('_', ' ').title()} Page",
            'url': f"/{'' if template_path.stem == 'homepage' else template_path.stem + '/'}",
            'content': text,
        })
    return docs


def collect_database_documents():
    docs = []

    for blog in BlogPost.objects.filter(status='published').select_related('author__user'):
        docs.append({
            'source_type': 'blog_post',
            'source_id': str(blog.pk),
            'title': blog.title,
            'url': reverse('blog_detail', kwargs={'slug': blog.slug}),
            'content': f"{blog.title}\n{blog.excerpt}\n{blog.content}\nCategory: {blog.get_category_display()}",
        })

    doctors = Doctor.objects.select_related('user').prefetch_related('specializations', 'primary_focuses')
    for doctor in doctors:
        schedule = []
        for item in DoctorSchedule.objects.filter(doctor=doctor, is_available=True):
            schedule.append(f"{item.get_day_of_week_display()} {item.start_time}-{item.end_time}")
        docs.append({
            'source_type': 'doctor_profile',
            'source_id': str(doctor.pk),
            'title': f"Doctor Profile: {doctor.name or doctor.user.get_full_name()}",
            'url': reverse('doctor_details', kwargs={'doctor_id': doctor.pk}),
            'content': (
                f"Doctor name: {doctor.name or doctor.user.get_full_name()}. "
                f"Specializations: {doctor.specialty}. Primary focus: {doctor.primary_focus}. "
                f"Qualification: {doctor.qualification}. Experience: {doctor.years_of_experience} years. "
                f"Bio: {doctor.bio}. Clinic: {doctor.clinic_name or ''} {doctor.clinic_address or ''}. "
                f"Available online: {doctor.available_online}. Emergency support: {doctor.emergency_support}. "
                f"Consultation fee: {doctor.consultation_fee or 'not listed'}. Schedule: {', '.join(schedule) or 'not listed'}."
            ),
        })

    for template in HealthTaskTemplate.objects.filter(is_active=True):
        docs.append({
            'source_type': 'health_task_template',
            'source_id': str(template.pk),
            'title': f"Health Task: {template.title}",
            'url': '/patient/dashboard/',
            'content': f"{template.title}. Category: {template.get_category_display()}. {template.description}",
        })

    for question in AssessmentQuestion.objects.all():
        docs.append({
            'source_type': 'assessment_question',
            'source_id': str(question.pk),
            'title': f"Assessment Question: {question.category}",
            'url': '/patient/assessment/',
            'content': f"Assessment question category {question.category}: {question.question_text}",
        })

    for specialization in DoctorSpecialization.objects.filter(is_active=True):
        docs.append({
            'source_type': 'doctor_specialization',
            'source_id': str(specialization.pk),
            'title': f"Doctor Specialization: {specialization.label}",
            'url': '/patient/doctors/',
            'content': f"Doctor specialization option: {specialization.label} ({specialization.value}).",
        })

    for focus in DoctorPrimaryFocus.objects.filter(is_active=True):
        docs.append({
            'source_type': 'doctor_primary_focus',
            'source_id': str(focus.pk),
            'title': f"Doctor Primary Focus: {focus.label}",
            'url': '/patient/doctors/',
            'content': f"Doctor primary focus option: {focus.label} ({focus.value}).",
        })

    return docs


def extract_template_text(raw):
    cleaned = re.sub(r'<script[\s\S]*?</script>', ' ', raw, flags=re.IGNORECASE)
    cleaned = re.sub(r'<style[\s\S]*?</style>', ' ', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'{%[\s\S]*?%}|{{[\s\S]*?}}|{#[\s\S]*?#}', ' ', cleaned)
    cleaned = re.sub(r'<[^>]+>', ' ', cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip()


def chunk_text(text, max_chars=1800, overlap=120):
    text = re.sub(r'\s+', ' ', text).strip()
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            boundary = text.rfind('. ', start, end)
            if boundary > start + 300:
                end = boundary + 1
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(0, end - overlap)
    return chunks


def local_hash_embedding(text, dimensions=LOCAL_EMBED_DIM):
    vector = [0.0] * dimensions
    tokens = re.findall(r'[a-z0-9]{2,}', text.lower())
    for token in tokens:
        digest = hashlib.md5(token.encode('utf-8')).digest()
        index = int.from_bytes(digest[:4], 'big') % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign
    return normalize_vector(vector)


def normalize_vector(vector):
    values = [float(value) for value in vector]
    norm = math.sqrt(sum(value * value for value in values))
    if not norm:
        return values
    return [value / norm for value in values]


def cosine_similarity(left, right):
    if not left or not right:
        return 0.0
    size = min(len(left), len(right))
    return sum(float(left[index]) * float(right[index]) for index in range(size))


def tokenize(text):
    tokens = []
    for token in re.findall(r'[a-z0-9]{2,}', text.lower()):
        token = TOKEN_SYNONYMS.get(token, token)
        if len(token) > 4 and token.endswith('s') and token not in {'stress'}:
            token = token[:-1]
        if token not in STOPWORDS:
            tokens.append(token)
    return tokens


def lexical_similarity(query_tokens, text):
    if not query_tokens:
        return 0.0
    doc_tokens = set(tokenize(text))
    if not doc_tokens:
        return 0.0
    overlap = len(query_tokens & doc_tokens)
    return overlap / math.sqrt(len(query_tokens) * len(doc_tokens))


def _source_payload(context):
    return {
        'title': context.get('title', ''),
        'url': context.get('url', ''),
        'score': context.get('score', 0),
    }


def schedule_knowledge_sync():
    try:
        sync_knowledge_base()
    except Exception:
        logger.exception('Knowledge sync failed.')

