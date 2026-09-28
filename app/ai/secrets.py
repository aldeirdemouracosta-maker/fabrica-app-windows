
from __future__ import annotations
import os

SERVICE_NAME = "FabricaApp"

class SecretStoreError(RuntimeError):
    pass

class SecretStore:
    """
    Usa keyring. No Windows, normalmente usa o Windows Credential Manager.
    Nenhuma chave é gravada no JSON de configuração.
    """
    def __init__(self):
        try:
            import keyring
        except Exception as e:
            raise SecretStoreError("Pacote 'keyring' não está disponível.") from e
        self.keyring = keyring

    def set(self, profile_id: str, secret: str):
        self.keyring.set_password(SERVICE_NAME, profile_id, secret)

    def get(self, profile_id: str) -> str | None:
        return self.keyring.get_password(SERVICE_NAME, profile_id)

    def delete(self, profile_id: str):
        try:
            self.keyring.delete_password(SERVICE_NAME, profile_id)
        except Exception:
            pass
