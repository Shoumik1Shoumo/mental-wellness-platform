# Chatbot Knowledge Base

This folder contains local Markdown documents for the free chatbot stack:

1. Crisis rules are checked first in code.
2. Platform questions use RAG over platform pages, doctors, assessments, and static project docs.
3. General wellness questions use curated Markdown wellness docs plus Gemini when enabled.
4. If Gemini is not running, the chatbot still uses RAG-based local fallback responses.

After editing these files, run:

```bash
python manage.py sync_chatbot_knowledge
```

For the free local AI model, install Gemini and run:

```bash
Use Gemini 3.5 Flash API configuration
gemini serve
```

Then set `.env`:

```env
CHATBOT_AI_ENABLED=True
CHATBOT_AI_PROVIDER=gemini
OPENAI_COMPAT_BASE_URL=https://your-provider-endpoint/v1
OPENAI_COMPAT_MODEL=gemini-3.5-flash
```
