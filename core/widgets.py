"""Presentation-only form widgets. Stored values and validation are not changed."""
import re
from decimal import Decimal

from django import forms


class NumberInput(forms.NumberInput):
    """Fill number boxes without surplus zeros: 5.000 is shown as 5."""

    def format_value(self, value):
        if isinstance(value, Decimal):
            value = format(value, 'f')
        if isinstance(value, str) and re.fullmatch(r'-?\d+\.\d*', value):
            value = value.rstrip('0').rstrip('.')
        return super().format_value(value)
