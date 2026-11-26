"""How numbers are shown: decimal comma, no thousands separator and no surplus zeros.

Material quantities show up to two decimals and measures (m, m², m³) up to three,
always without rounding. These filters never change calculated or stored values.
"""
from django import template

from core.finishing import precise_quantity, decimal_quantity, quantity_places


register = template.Library()


def shown(value, places):
    return '' if value is None or value == '' else decimal_quantity(value, places)


@register.filter
def measure(value):
    return shown(value, 3)


@register.filter
def result_quantity(value):
    return shown(value, 2)


@register.filter
def material_quantity(value, unit):
    return shown(value, quantity_places(unit))


@register.filter
def difference_sign(value, unit):
    """Add "+" only when the shown difference is above zero (never "+0")."""
    text = shown(value, quantity_places(unit))
    return '+' if text not in ('', '0') and not text.startswith('-') else ''


@register.filter
def entered(value):
    """Data typed by the user or fixed by a formula: every decimal, without surplus zeros."""
    return '' if value is None or value == '' else precise_quantity(value)
