"""Django validator and form fields for email-validation.org.

>>> from email_validation_django import validate_email_deliverable, DeliverableEmailField

Docs: https://email-validation.org/docs/guides/django/
"""

from .fields import DeliverableEmailField, DeliverableEmailFormField
from .validators import DeliverableEmailValidator, validate_email_deliverable

__all__ = [
    "DeliverableEmailField",
    "DeliverableEmailFormField",
    "DeliverableEmailValidator",
    "validate_email_deliverable",
]
__version__ = "0.2.9"
