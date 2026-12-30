"""``validate_email_deliverable`` and ``DeliverableEmailValidator``."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext_lazy as _

from . import checker

#: The messages, by verdict. Translatable; pass ``messages=`` to replace one.
MESSAGES = {
    "invalid": _("This address cannot receive email. Please check it for typos."),
    "disposable": _("Please use a permanent email address, not a disposable one."),
    "refused": _("Please use a different email address."),
    "catch_all": _("We could not confirm that this address can receive email. Please use another address."),
    "unknown": _("We could not confirm that this address can receive email. Please try again or use another address."),
    "unavailable": _("We could not check this address right now. Please try again in a moment."),
}


@deconstructible(path="email_validation_django.DeliverableEmailValidator")
class DeliverableEmailValidator:
    """Fails an address that cannot receive email (by default only ``invalid``; see the ``EMAIL_VALIDATION`` setting).

    ``fail_on``: the statuses that fail instead of the setting's; ``fail_open``: whether the address passes when the
    check cannot finish; ``messages``: replacements for :data:`MESSAGES`, by verdict; ``stop_on_remove``: whether an
    address whose action is ``remove`` fails whatever its status (default: the setting's).
    """

    def __init__(
        self,
        fail_on: Iterable[str] | None = None,
        fail_open: bool | None = None,
        messages: Mapping[str, str] | None = None,
        stop_on_remove: bool | None = None,
    ) -> None:
        self.fail_on = None if fail_on is None else list(checker.statuses(fail_on))
        self.fail_open = fail_open
        self.messages = dict(messages or {})
        self.stop_on_remove = checker.on_remove(stop_on_remove)

    def __call__(self, value: object) -> None:
        verdict = checker.verdict(value, self.fail_on, self.fail_open, self.stop_on_remove)
        if verdict is not None:
            raise ValidationError(self.messages.get(verdict, MESSAGES[verdict]), code=f"email_{verdict}")

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, DeliverableEmailValidator)
            and self.fail_on == other.fail_on
            and self.fail_open == other.fail_open
            and self.messages == other.messages
            and self.stop_on_remove == other.stop_on_remove
        )

    def __hash__(self) -> int:
        return hash((tuple(self.fail_on or ()), self.fail_open, self.stop_on_remove))


#: The validator with the project's settings: ``validators=[validate_email_deliverable]``.
validate_email_deliverable = DeliverableEmailValidator()
