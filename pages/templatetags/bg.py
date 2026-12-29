from django import template

register = template.Library()


@register.filter
def in_place(name):
    """'в Х' or, before a word starting with в/ф, 'във Х'."""
    name = str(name)
    return f"{'във' if name[:1] in 'вфВФ' else 'в'} {name}"
