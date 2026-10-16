"""Verify a data-only producer's public-key signature; never loads a private key."""
import json

def message_bytes(record):
    return json.dumps({k:v for k,v in record.items() if k!='signature_hex'},sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def verify_record(source,record):
    if source.get('fixture') is True:return False # fixture bypass is never authenticated market evidence
    key=source.get('producer_public_key_hex');signature=record.get('signature_hex')
    if not key or not signature:raise ValueError('UNSIGNED_OR_UNIDENTIFIED_SOURCE_RECORD')
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(bytes.fromhex(signature),message_bytes(record))
    except ImportError as e:raise ValueError('SOURCE_SIGNATURE_VERIFIER_UNAVAILABLE') from e
    except Exception as e:raise ValueError('INVALID_SOURCE_RECORD_SIGNATURE') from e
    return True
