from django import template
from decimal import Decimal, InvalidOperation

register = template.Library()


@register.filter
def inr(value):
    try:
        amount = Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        amount = Decimal("0")
    return f"\u20b9{amount:,.2f}"
