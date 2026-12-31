"""Protecao das rotas de escrita. O token e so do servidor: nunca o coloque no frontend."""
import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

_bearer = HTTPBearer(auto_error=False, description="Token administrativo (ADMIN_API_TOKEN)")


def exigir_admin(
    credenciais: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    """Sem ADMIN_API_TOKEN configurado, a escrita fica desativada para todos."""
    esperado = settings.admin_api_token.get_secret_value()
    if not esperado:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Escrita desativada neste servidor")

    recebido = credenciais.credentials if credenciais else ""
    if not secrets.compare_digest(recebido.encode(), esperado.encode()):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Token administrativo ausente ou invalido",
            headers={"WWW-Authenticate": "Bearer"},
        )
