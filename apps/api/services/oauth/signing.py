"""RS256 signing for the loopback issuer. No private material in metadata."""

from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp.shared.auth import OAuthMetadata
from pydantic import AnyHttpUrl, StrictInt, ValidationError

from apps.api.db.models import OAuthGrant
from apps.api.db.serialization import CedarSchema
from apps.api.schemas.oauth import LocalIssuer


class IssuerMetadata(OAuthMetadata):
    jwks_uri: AnyHttpUrl


class PublicKey(CedarSchema):
    kty: Literal["RSA"] = "RSA"
    use: Literal["sig"] = "sig"
    alg: Literal["RS256"] = "RS256"
    kid: str
    n: str
    e: str


class PublicKeys(CedarSchema):
    keys: list[PublicKey]


class AccessClaims(CedarSchema):
    sub: UUID
    grant_id: UUID
    client_id: str
    scope: Literal["cedar.read"]
    jti: UUID
    iat: StrictInt
    exp: StrictInt


class AccessVerifier:
    """Uses the same local public key as JWKS, without HTTP or private key access."""

    def __init__(self, public: rsa.RSAPublicKey, kid: str, issuer: str, resource: str) -> None:
        self.public = public
        self.kid = kid
        self.issuer = issuer
        self.resource = resource

    def verify(self, token: str) -> AccessClaims | None:
        try:
            header = jwt.get_unverified_header(token)
            if header.get("kid") != self.kid or header.get("typ") != "at+jwt":
                return None
            payload = jwt.decode(
                token,
                self.public,
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.resource,
                options={"strict_aud": True, "require": ["iss", "aud", "iat", "exp", "sub", "jti"]},
            )
            claims = AccessClaims.model_validate(payload)
        except (jwt.PyJWTError, ValidationError, ValueError, TypeError, OverflowError):
            return None
        return claims if claims.exp > claims.iat else None


class TokenSigner:
    def __init__(self, issuer: LocalIssuer, filename: str | None) -> None:
        self.issuer = str(AnyHttpUrl(issuer.origin))
        if filename:
            key = serialization.load_pem_private_key(Path(filename).read_bytes(), password=None)
            if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
                raise ValueError("Expected an RSA signing key of at least 2048 bits")
        else:
            # The built-in issuer is loopback-only. Single-process development default.
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._key = key
        public = key.public_key()
        der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.kid = sha256(der).hexdigest()
        self.verifier = AccessVerifier(public, self.kid, self.issuer, issuer.resource)
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(public, as_dict=True)
        self.jwks = PublicKeys(keys=[PublicKey(kid=self.kid, n=jwk["n"], e=jwk["e"])])

    def sign(self, grant: OAuthGrant, issued: int, expires: int) -> str:
        return jwt.encode(
            {
                "iss": self.issuer,
                "aud": grant.resource,
                "sub": str(grant.user_id),
                "client_id": grant.client_id,
                "scope": grant.scope,
                "grant_id": str(grant.id),
                "iat": issued,
                "exp": expires,
                "jti": str(uuid4()),
            },
            self._key,
            algorithm="RS256",
            headers={"typ": "at+jwt", "kid": self.kid},
        )
