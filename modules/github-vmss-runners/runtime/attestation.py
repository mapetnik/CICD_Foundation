"""Verify the runner VM's Entra identity and signed Azure IMDS challenge."""

import base64
import json
import subprocess
from datetime import datetime, timedelta, timezone
from uuid import UUID


def verify_entra_token(token, tenant_id, audience, principal_id):
    import jwt

    tenant = str(UUID(tenant_id))
    keys = jwt.PyJWKClient(f"https://login.microsoftonline.com/{tenant}/discovery/keys", timeout=5)
    claims = jwt.decode(
        token,
        keys.get_signing_key_from_jwt(token).key,
        algorithms=["RS256"],
        audience=audience,
        issuer=f"https://sts.windows.net/{tenant}/",
        options={"require": ["exp", "nbf", "iat", "oid", "tid"]},
    )
    if claims["tid"] != tenant or UUID(claims["oid"]) != UUID(principal_id):
        raise PermissionError("Token does not belong to the runner managed identity")


def signed_imds_claims(document, signer_bundle):
    """Use an administrator-managed bundle of approved IMDS signer certificates."""
    if document.get("encoding") != "pkcs7" or len(document.get("signature", "")) > 65536:
        raise ValueError("Unexpected IMDS attestation encoding or size")
    result = subprocess.run(
        [
            "openssl", "cms", "-verify", "-inform", "DER", "-binary",
            "-nointern", "-certfile", signer_bundle, "-CAfile", signer_bundle,
            "-no-CApath", "-no-CAstore", "-partial_chain", "-purpose", "any",
        ],
        input=base64.b64decode(document["signature"], validate=True),
        capture_output=True,
        timeout=5,
        check=False,
    )
    if result.returncode:
        raise PermissionError("IMDS document signature verification failed")
    return json.loads(result.stdout)


def _timestamp(value):
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        date = datetime.strptime(value, "%m/%d/%Y %H:%M:%S %p").replace(tzinfo=timezone.utc)
    if date.tzinfo is None:
        raise ValueError("IMDS timestamp lacks a timezone")
    return date


def verify_instance_claims(claims, challenge, arm_instance, subscription_id, now):
    timestamps = claims["timeStamp"]
    created = _timestamp(timestamps["createdOn"])
    expires = _timestamp(timestamps["expiresOn"])
    if (
        challenge.expires_at <= now
        or claims["nonce"] != challenge.nonce
        or UUID(claims["vmId"]) != UUID(arm_instance.vm_id)
        or UUID(claims["subscriptionId"]) != UUID(subscription_id)
        or created < challenge.created_at - timedelta(seconds=30)
        or created > now + timedelta(seconds=30)
        or not created < expires
        or expires <= now
    ):
        raise PermissionError("IMDS attestation does not match the current VM and challenge")
    return arm_instance
