import hmac
from collections.abc import Mapping

from langgraph_sdk import Auth

from openswe.config import ENV

auth = Auth()


def _extract_api_key(headers: Mapping[bytes, bytes] | None) -> str:
    if not headers:
        return ""
    for key, value in headers.items():
        if key.lower() == b"x-api-key":
            return value.decode("latin-1").strip()
    return ""


@auth.authenticate
async def authenticate(
    authorization: str | None = None,
    headers: dict[bytes, bytes] | None = None,
) -> Auth.types.MinimalUserDict:
    token = ENV.OPEN_SWE_LOCAL_AUTH_TOKEN.optional()
    if not token:
        raise Auth.exceptions.HTTPException(status_code=401, detail="Auth token not configured")
    scheme, _, supplied = authorization.partition(" ") if authorization else ("", "", "")
    if scheme.lower() == "bearer" and hmac.compare_digest(supplied, token):
        return {"identity": "local-user"}
    api_key = _extract_api_key(headers)
    if api_key and hmac.compare_digest(api_key, token):
        return {"identity": "local-user"}
    raise Auth.exceptions.HTTPException(status_code=401, detail="Invalid credentials")
