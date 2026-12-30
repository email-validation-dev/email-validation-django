# email-validation.org for Django

A validator and form and model fields that fail addresses that cannot receive email, checked with the
[email-validation.org](https://email-validation.org/) API through the official Python SDK (`email-validation-sdk`).

```python
from django import forms
from django.db import models
from email_validation_django import DeliverableEmailField, DeliverableEmailFormField, validate_email_deliverable

class SignupForm(forms.Form):
    email = DeliverableEmailFormField()                       # forms.EmailField + the check

class User(models.Model):
    email = DeliverableEmailField(unique=True)                # models.EmailField + the check of a new or changed address

email = forms.EmailField(validators=[validate_email_deliverable])
```

Docs: https://email-validation.org/docs/guides/django/. Django 5.2.20, 6.0.11 or 6.1.4, or a later one of these series,
and Python 3.11 or newer (tested with Django 5.2 and 6.1).

**Have an older Django? Update it within its series first, for example
`python -m pip install --upgrade "Django~=5.2.20"`.** Otherwise pip moves your Django to the newest version when it installs this package. Older
versions have [published weaknesses](https://docs.djangoproject.com/en/6.1/releases/security/) of critical and high
severity, in Django itself and not in this package. Django 4.2.30, the last 4.2, still works (`"Django~=4.2.30"`), but
4.2 gets no security fixes any more: please move to 5.2 or later.

## Install

```bash
pip install email-validation-django
```

pip also installs Django and the official Python SDK (`email-validation-sdk`). Set your API key in the environment as
`EV_API_KEY` (never in code), and in `settings.py`:

```python
EMAIL_VALIDATION = {
    "STOP_ON_REMOVE": True,  # also refuse known spam traps and complainers
}
```

`INSTALLED_APPS` needs it only for messages in another language than
English (below).

## Settings

All optional, in `settings.EMAIL_VALIDATION` (a dict):

| Key | Default | |
|---|---|---|
| `API_KEY` | the `EV_API_KEY` environment variable | your key |
| `BASE_URL` | `EV_BASE_URL`, else `https://api.email-validation.org` | `https://api-eu.email-validation.org` for EU data residency (the same key works). Must be `https://` (plain `http://` only to `localhost`, `127.0.0.1` or `[::1]`); otherwise nothing is sent and `FAIL_OPEN` decides. Set but empty counts the same, and the warning names the setting: leave it unset for the default |
| `FAIL_ON` | `["invalid"]` | the statuses that fail; `catch_all` and `unknown` pass unless listed |
| `BLOCK_DISPOSABLE` | `False` | also fail `disposable` |
| `STOP_ON_REMOVE` | `False` | `True`, as above, also fails every result with the action `remove`, whatever its status and whatever `FAIL_ON` says: a known spam trap or complainer is `valid` with `remove`. An `unknown` result never fails by it |
| `FAIL_OPEN` | `True` | a check that cannot finish passes (see below) |
| `TIMEOUT` / `CLIENT_TIMEOUT` | `5` / `8` | seconds the API may spend / this app waits |
| `CACHE` / `CACHE_TTL` | `"default"` / `3600` | the cache alias and seconds a result is kept; a full mailbox and a `catch_all` 24 hours at most |

A validator or field can also take `fail_on=[...]`, `fail_open=...` and `stop_on_remove=...`; `DeliverableEmailValidator(messages={...})`
replaces a message.

## What it does

- **Fail open.** A check that cannot finish (a timeout, no connection, a 5xx or 429 answer, no credits, no key or a
  wrong setting) lets the address through and logs a warning on the `email_validation_django` logger with the error code and request id,
  never the address. With `FAIL_OPEN: False` the field fails with "We could not check this address right now. Please
  try again in a moment."
- **A new or changed address only.** The model field does not check the address a saved object already has: a user
  whose mailbox has died since can still save the rest of a profile, in a model form or with `full_clean()`. The form
  field and the validator know no object and check what they are given: in a form that edits a saved user, use the
  model field.
- **Fast.** The API may spend 5 seconds, the app waits 8, and nothing is retried. A malformed address is refused
  by Django's own check and never sent.
- **One charge per address.** Each completed check costs one credit; `unknown` results, malformed addresses and the
  test addresses on `sandbox.email-validation.org` are free. A result is kept in Django's cache under a SHA-256 hash
  of the trimmed, lower-cased address, so a form sent again is as a rule not charged again. `unknown`
  results are not kept.
- **Messages** are `gettext_lazy` strings, in English, and in German, Spanish, French and Brazilian Portuguese once
  `"email_validation_django"` is in `INSTALLED_APPS` (your project's own locale files win); their codes are
  `email_invalid`, `email_disposable`, `email_refused` (only by `STOP_ON_REMOVE`), `email_catch_all`, `email_unknown`
  and `email_unavailable`. They never show the
  API's own error text.

## A shorter wait

A visitor waits 8 seconds at most. For a form that must answer sooner, lower the setting that is yours:

```python
EMAIL_VALIDATION = {"CLIENT_TIMEOUT": 3}
```

After 3 seconds the form goes on. The address passes and the log has one warning with the code `timeout`, or the field
fails with "We could not check …" when `FAIL_OPEN` is `False`. The check may still finish on our side and use its
credit, and its result is not kept, so do not go lower than you need. `TIMEOUT` is the API's own limit and stays at 5,
its lowest.

## Licence

MIT (see `LICENSE`)
