"""
System checks for keys, secrets and database roles (`manage.py check`; the warnings also under `check --deploy`).
Existing installs keep starting with their current configuration: only a configuration that would lose data or cannot
work is an error.

- hajiri.E010: the data keys are misconfigured (a version given twice, the same key under two versions, a gap in the
  versions, an active version that is not configured, or a key that is not 32 bytes of base64). Ciphertexts sealed
  with a missing version could not be read, so this stops `migrate` and the start scripts.
"""
from django.core.checks import Error, Tags, register
from django.core.exceptions import ImproperlyConfigured


@register(Tags.security)
def data_keys(app_configs, **kwargs):
    from hajiri.core.crypto import keyring_from_settings
    try:
        keyring_from_settings()
    except ImproperlyConfigured as e:
        return [Error(f'The data keys are misconfigured: {e}.',
                      hint='Fix DATA_ENCRYPTION_KEYS / DATA_ENCRYPTION_KEY_ACTIVE (docs/security/KEY_MANAGEMENT.md). Never '
                           'remove a version while any ciphertext or backup still uses it.',
                      id='hajiri.E010')]
    return []
