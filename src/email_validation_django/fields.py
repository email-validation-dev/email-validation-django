"""Form and model fields: Django's EmailField, then the deliverability check once the format is right."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from django import forms
from django.db import models

from .validators import DeliverableEmailValidator


class DeliverableEmailFormField(forms.EmailField):
    """``forms.EmailField`` that also fails undeliverable addresses (checked only once the format is valid)."""

    def __init__(
        self,
        *,
        fail_on: Iterable[str] | None = None,
        fail_open: bool | None = None,
        stop_on_remove: bool | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.deliverable = DeliverableEmailValidator(fail_on, fail_open, stop_on_remove=stop_on_remove)

    def run_validators(self, value: Any) -> None:
        super().run_validators(value)  # a malformed address stops here: nothing is sent
        if value not in self.empty_values:
            self.deliverable(value)


class DeliverableEmailField(models.EmailField):
    """``models.EmailField`` that also fails undeliverable addresses in ``full_clean()`` and model forms.

    The address a saved object already has in the database is not checked again: a user whose mailbox has died since
    must still be able to save the rest of a profile.
    """

    def __init__(
        self,
        *args: Any,
        fail_on: Iterable[str] | None = None,
        fail_open: bool | None = None,
        stop_on_remove: bool | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        # Read once: a generator passed here would be used up by list() and reach the validator empty, so nothing
        # would ever fail (a silent fail-open). The validator gets the same list that deconstruct() writes.
        self.fail_on = None if fail_on is None else list(fail_on)
        self.fail_open = fail_open
        self.stop_on_remove = stop_on_remove
        self.deliverable = DeliverableEmailValidator(self.fail_on, fail_open, stop_on_remove=stop_on_remove)

    def run_validators(self, value: Any) -> None:
        super().run_validators(value)  # a malformed address stops here: nothing is sent
        if value not in self.empty_values:
            self.deliverable(value)

    def clean(self, value: Any, model_instance: models.Model | None) -> Any:
        value = self.to_python(value)
        if not self._unchanged(value, model_instance):
            return super().clean(value, model_instance)
        # EmailField's own clean, without the check
        self.validate(value, model_instance)
        models.EmailField.run_validators(self, value)
        return value

    def _unchanged(self, value: Any, instance: models.Model | None) -> bool:
        """Whether ``instance`` is saved with this very address (one query by its primary key)."""
        # a field inside another one (a list of addresses) has no name of its own to look for
        if value in self.empty_values or instance is None or instance._state.adding or instance.pk is None:
            return False
        saved = type(instance)._base_manager.using(instance._state.db).filter(pk=instance.pk)
        # compared here: a database can take two addresses for one (accents, capital letters)
        return saved.values_list(self.attname, flat=True).first() == value

    def deconstruct(self) -> tuple[str, str, list[Any], dict[str, Any]]:
        name, path, args, kwargs = super().deconstruct()
        if self.fail_on is not None:
            kwargs["fail_on"] = self.fail_on
        if self.fail_open is not None:
            kwargs["fail_open"] = self.fail_open
        if self.stop_on_remove is not None:
            kwargs["stop_on_remove"] = self.stop_on_remove
        return name, path, args, kwargs
