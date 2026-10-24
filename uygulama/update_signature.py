"""Ed25519 signature verification using libsodium through PyNaCl."""
import _cffi_backend  # Required by libsodium; explicitly include it in frozen builds.
from nacl.signing import VerifyKey
from nacl.exceptions import BadSignatureError

def verify(public_key,message,signature):
    if not isinstance(public_key,bytes) or not isinstance(signature,bytes) or len(public_key)!=32 or len(signature)!=64:
        return False
    try:
        VerifyKey(public_key).verify(message,signature)
        return True
    except (BadSignatureError,ValueError,TypeError):
        return False
