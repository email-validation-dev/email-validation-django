# Changelog

All notable changes to `email-validation-django`. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the package uses [Semantic Versioning](https://semver.org/).

## [0.2.9] - 2026-12-30

- `STOP_ON_REMOVE`: also refuses every address whose result has the action `remove`, whatever its status and whatever
  `FAIL_ON` says. A known spam trap or complainer is `valid` with the action `remove`; the person gets the code
  `email_refused` and a neutral sentence. An `unknown` result is never refused by it. It is off unless you set it, so
  an update alone refuses nobody else. To turn it on: `EMAIL_VALIDATION = {"STOP_ON_REMOVE": True}`, or
  `stop_on_remove=True` on one field or validator. With it on, an answer kept before may be asked for once more, for
  one credit. You need not empty your cache.

## [0.2.8] - 2026-12-23

- A full mailbox and a `catch_all` are kept for 24 hours at most, as in our API, whatever `CACHE_TTL` says.
  An answer kept before this update stays until its old time is over and then ends by itself: do not empty your cache for it.

## [0.2.7] - 2026-12-23

- Security fixes. Please update to 0.2.7.

## [0.2.5] - 2026-12-22

- Security fixes. Please update to 0.2.5.

## [0.2.4] - 2026-12-22

If you have a version before 0.2.4, replace it now: it is a file you downloaded, so it does not update by itself.

### Fixed

- Fixes for sign-up forms. Please update to 0.2.4.

### Security

- Security fixes. Please update to 0.2.4.

## [0.2.3] - 2026-12-22

- The messages are also in German, Spanish, French and Brazilian Portuguese: add `"email_validation_django"` to
  `INSTALLED_APPS`. Without it they stay English, as before. Translations of your own still win.
- The README shows how to make a form wait less than 8 seconds.

## [0.2.2] - 2026-12-22

### Fixed

- `DeliverableEmailField` no longer checks the address a saved object already has. A model form that shows the address,
  and `full_clean()`, checked it at every save, so a user whose mailbox had died since could not save the rest of a
  profile. A new object and a changed address are checked as before. It costs one query by primary key.

## [0.2.1] - 2026-12-22

### Security

- Security fixes. Please update to 0.2.2.

### Changed

- Needs Django 5.2.20, 6.0.11 or 6.1.4, or a later one of these series (was any from 4.2 on). On an older one, update
  it within its series first, for example `python -m pip install --upgrade "Django~=5.2.20"`: otherwise pip moves it
  to the newest version when it installs this package. Django 4.2.30, the last 4.2, still works, but Django no longer
  updates 4.2: please move to 5.2 or later. This package's code is unchanged.

## [0.2.0] - 2026-12-16

### Changed

- An endpoint that is set but empty or blank (`EMAIL_VALIDATION["BASE_URL"]` or `EV_BASE_URL`) is now refused, like
  any endpoint the package will not use: nothing is sent, every check logs a warning that names the setting, and
  `FAIL_OPEN` decides (by default the address passes unchecked). Not setting it (or `None` in the setting) still means
  the US endpoint. If your setup passes an empty value, unset it or give an endpoint.

## [0.1.0] - 2026-11-27

First release.

### Fixed before publishing

- Requires Python 3.11 or newer (`requires-python`, README, guide), as the Python SDK it depends on does.
- `DeliverableEmailField(fail_on=…)` reads `fail_on` once: a generator was used up by the field and reached the
  validator empty, so nothing failed.

### Added

- `validate_email_deliverable` and `DeliverableEmailValidator`: a Django validator that checks the address with the
  email-validation.org API through the official Python SDK (`email-validation-sdk` 1.x) and fails the statuses in
  `FAIL_ON` (default `invalid`; `BLOCK_DISPOSABLE` adds `disposable`).
- `DeliverableEmailFormField` (a `forms.EmailField`) and `DeliverableEmailField` (a `models.EmailField`, checked in
  `full_clean()`), each taking `fail_on=` and `fail_open=`.
- Fails open by default: a check that cannot finish (a timeout, no connection, a 5xx or 429 answer, no credits, no
  key) lets the address through and logs a warning on the `email_validation_django` logger without the address;
  `FAIL_OPEN: False` fails the field with the code `email_unavailable` instead.
- Results other than `unknown` are kept in Django's cache for `CACHE_TTL` seconds under a SHA-256 hash of the
  trimmed, lower-cased address, so a form sent again is not charged again.
- Translatable (`gettext_lazy`) messages with the codes `email_invalid`, `email_disposable`, `email_catch_all`,
  `email_unknown` and `email_unavailable`.
- Settings in `settings.EMAIL_VALIDATION`: `API_KEY` (default `EV_API_KEY`), `BASE_URL` (default `EV_BASE_URL`, else
  the US endpoint; https only), `FAIL_ON`, `BLOCK_DISPOSABLE`, `FAIL_OPEN`, `TIMEOUT`, `CLIENT_TIMEOUT`, `CACHE` and
  `CACHE_TTL`.
- The key stays out of logs, the cache and error reports. An answer's error code and request id are logged only in
  the API's own shape, and never when they hold part of the key. Only the five statuses are cached. The frame
  variables that hold the key show as `********` in Django's error reports (`sensitive_variables`).
