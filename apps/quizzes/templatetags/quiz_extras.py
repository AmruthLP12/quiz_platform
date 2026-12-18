from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def with_code(value):
    """Show `backtick text` as code. Everything is escaped first, so it is safe."""
    parts = str(escape(value)).split("`")
    return mark_safe("".join(f"<code>{p}</code>" if i % 2 else p for i, p in enumerate(parts)))
