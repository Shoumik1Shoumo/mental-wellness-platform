import json
from urllib import error, request
from urllib.parse import urlencode

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Safely check configured chatbot AI connectivity without printing secrets.'

    def handle(self, *args, **options):
        enabled = bool(getattr(settings, 'CHATBOT_AI_ENABLED', False))
        provider = (getattr(settings, 'CHATBOT_AI_PROVIDER', 'ollama') or '').lower()
        timeout = getattr(settings, 'CHATBOT_TIMEOUT', 6)

        if not enabled:
            self.stdout.write(self.style.WARNING('Chatbot AI is disabled. RAG and Local fallback will be used.'))
            return

        if provider == 'ollama':
            self._check_ollama(timeout)
            return

        if provider == 'gemini':
            self._check_gemini(timeout)
            return

        if provider in ('openai_compatible', 'openai-compatible'):
            self._check_openai_compatible(timeout)
            return

        self.stdout.write(self.style.WARNING('Unsupported chatbot provider configured. RAG and Local fallback will be used.'))

    def _check_ollama(self, timeout):
        base_url = getattr(settings, 'OLLAMA_BASE_URL', 'http://localhost:11434').rstrip('/')
        model = getattr(settings, 'OLLAMA_MODEL', 'llama3.2:3b')
        payload = {
            'model': model,
            'stream': False,
            'messages': [{'role': 'user', 'content': 'Reply with OK.'}],
            'options': {'temperature': 0, 'num_predict': 8},
        }
        req = request.Request(
            f'{base_url}/api/chat',
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with request.urlopen(req, timeout=timeout) as response:
                status_code = getattr(response, 'status', 200)
            if 200 <= status_code < 300:
                self.stdout.write(self.style.SUCCESS(f'Ollama chatbot connectivity check succeeded using model {model}.'))
            else:
                self.stdout.write(self.style.WARNING('Ollama returned a non-success response. RAG and Local fallback will be used.'))
        except (TimeoutError, error.HTTPError, error.URLError, OSError, ValueError):
            self.stdout.write(self.style.WARNING('Ollama is unavailable or the model is missing. RAG and Local fallback will be used.'))

    def _check_gemini(self, timeout):
        api_key = getattr(settings, 'GEMINI_API_KEY', '')
        model = getattr(settings, 'GEMINI_MODEL', 'gemini-3.8-flash')
        if not api_key:
            self.stdout.write(self.style.WARNING('Gemini API key is missing. RAG and Local fallback will be used.'))
            return

        url = (
            'https://generativelanguage.googleapis.com/v1beta/models/'
            f'{model}:generateContent?{urlencode({"key": api_key})}'
        )
        payload = {
            'contents': [{'role': 'user', 'parts': [{'text': 'Reply with OK.'}]}],
            'generationConfig': {'maxOutputTokens': 8, 'temperature': 0},
        }
        req = request.Request(
            url,
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )

        try:
            with request.urlopen(req, timeout=timeout) as response:
                status_code = getattr(response, 'status', 200)
            if 200 <= status_code < 300:
                self.stdout.write(self.style.SUCCESS('Gemini chatbot connectivity check succeeded.'))
            else:
                self.stdout.write(self.style.WARNING('Gemini returned a non-success response. RAG and Local fallback will be used.'))
        except (TimeoutError, error.HTTPError, error.URLError, OSError, ValueError):
            self.stdout.write(self.style.WARNING('Gemini is unavailable or rejected the test request. RAG and Local fallback will be used.'))

    def _check_openai_compatible(self, timeout):
        from home.rag_chatbot import openai_compatible_chat
        import os

        base_url = getattr(settings, 'OPENAI_COMPAT_BASE_URL', '').rstrip('/')
        model = getattr(settings, 'OPENAI_COMPAT_MODEL', 'gemini-3.8-flash')
        runtime_key = getattr(settings, 'OPENAI_COMPAT_API_KEY', '')
        
        # Load from .env directly without exposing it
        env_path = os.path.join(settings.BASE_DIR, '.env')
        env_key = ''
        if os.path.exists(env_path):
            with open(env_path, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith('OPENAI_COMPAT_API_KEY='):
                        env_key = line.split('=', 1)[1].strip()
                        break
        
        has_key = bool(runtime_key)
        key_matches = has_key and (runtime_key == env_key)
        
        self.stdout.write(self.style.SUCCESS(f'Provider: openai_compatible'))
        
        configured_url = base_url
        if configured_url.endswith('/chat/completions'):
            endpoint = configured_url
        else:
            endpoint = configured_url + '/chat/completions'

        self.stdout.write(self.style.SUCCESS(f'Endpoint: {endpoint}'))
        self.stdout.write(self.style.SUCCESS(f'Model: {model}'))
        self.stdout.write(self.style.SUCCESS(f'Runtime API key present: {"yes" if has_key else "no"}'))
        self.stdout.write(self.style.SUCCESS(f'Runtime API key matches .env: {"true" if key_matches else "false"}'))

        if not has_key or not base_url:
            self.stdout.write(self.style.WARNING('OpenAI-compatible config is missing. RAG and Local fallback will be used.'))
            return
            
        system_prompt = 'You are a connectivity test.'
        user_prompt = 'Reply only OK.'

        try:
            # We use the actual function directly
            response = openai_compatible_chat(system_prompt, user_prompt, max_output_tokens=150, timeout=timeout, raise_errors=True)
            if response and response != '"':
                self.stdout.write(self.style.SUCCESS('OpenAI-compatible connectivity check succeeded.'))
            else:
                self.stdout.write(self.style.WARNING('OpenAI-compatible returned empty response. RAG and Local fallback will be used.'))
        except error.HTTPError as exc:
            error_body = exc.read().decode('utf-8')[:200] if exc.fp else ''
            self.stdout.write(self.style.ERROR(f'HTTP {exc.code} {exc.reason}'))
            if error_body:
                self.stdout.write(self.style.ERROR(f'Response: {error_body}'))
            self.stdout.write(self.style.WARNING('OpenAI-compatible returned a non-success response. RAG and Local fallback will be used.'))
        except Exception as exc:
            self.stdout.write(self.style.ERROR(f'Error: {str(exc)}'))
            self.stdout.write(self.style.WARNING('OpenAI-compatible is unavailable or rejected the test request. RAG and Local fallback will be used.'))
