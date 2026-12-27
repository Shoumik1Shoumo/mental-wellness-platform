import re
from django.utils.html import escape, linebreaks
from django.utils.safestring import mark_safe

def render_blog_content(value):
    """
    Safely renders blog content.
    Escapes HTML first, then applies bold markdown, then formats linebreaks.
    """
    if not value:
        return ''

    # 1. Escape HTML completely to prevent XSS
    escaped = escape(str(value))

    # 2. Convert markdown-style bold (**text**) to HTML (<strong>text</strong>)
    # Using re.sub with a non-greedy match to handle multiple bold blocks on one line
    # or spanning lines if needed, but [^\n]+? keeps it within a line, which is safer
    # for typical simple markdown bold.
    formatted = re.sub(
        r'\*\*([^\n]+?)\*\*',
        r'<strong>\1</strong>',
        escaped
    )

    # 3. Apply linebreaks to preserve paragraphs and newlines
    formatted = linebreaks(
        formatted,
        autoescape=False
    )

    # 4. Mark the resulting string as safe for template rendering
    return mark_safe(formatted)
