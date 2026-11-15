import os

try:
    from cryptography.fernet import Fernet, InvalidToken
    _CRYPTOGRAPHY_IMPORT_ERROR = None
except Exception as exc:
    Fernet = None

    class InvalidToken(Exception):
        pass

    _CRYPTOGRAPHY_IMPORT_ERROR = exc


class VaultSecurityError(Exception):
    """Raised when vault encryption/decryption cannot be performed."""


class VaultSecurity:
    def __init__(self, key_env_var='VAULT_ENCRYPTION_KEY'):
        self.key_env_var = key_env_var
        self._fernet = None

    def _ensure_crypto_available(self):
        if Fernet is None:
            raise VaultSecurityError(
                'Vault feature requires the "cryptography" package. '
                'Please install dependencies from requirements.txt to enable vault encryption.'
            ) from _CRYPTOGRAPHY_IMPORT_ERROR

    def _get_fernet(self):
        if self._fernet is not None:
            return self._fernet

        self._ensure_crypto_available()

        key_value = os.getenv(self.key_env_var)
        if not key_value:
            raise VaultSecurityError(
                f"Missing encryption key. Please set environment variable: {self.key_env_var}"
            )

        try:
            key_bytes = key_value.encode('utf-8')
            self._fernet = Fernet(key_bytes)
            return self._fernet
        except Exception as exc:
            raise VaultSecurityError(
                f"Invalid encryption key in {self.key_env_var}. Expected a valid Fernet key."
            ) from exc

    def encrypt_secret(self, plain_text):
        if plain_text is None:
            raise VaultSecurityError('Password cannot be empty')

        text = str(plain_text)
        if text.strip() == '':
            raise VaultSecurityError('Password cannot be empty')

        token = self._get_fernet().encrypt(text.encode('utf-8'))
        return token.decode('utf-8')

    def decrypt_secret(self, cipher_text):
        if not cipher_text:
            raise VaultSecurityError('Encrypted password is empty or missing')

        try:
            plain = self._get_fernet().decrypt(str(cipher_text).encode('utf-8'))
            return plain.decode('utf-8')
        except InvalidToken as exc:
            raise VaultSecurityError('Unable to decrypt password with current encryption key') from exc
        except Exception as exc:
            raise VaultSecurityError('Failed to decrypt password') from exc
