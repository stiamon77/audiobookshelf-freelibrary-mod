#!/usr/bin/env python3
"""The key that signs the app, worked out from the publisher's key of the module (text in FL_SIGNING_KEY).

Android does not take Ed25519 keys and wants the same certificate for every update, so both are derived: the same
publisher's key always gives the same pair, and there is no second secret to keep.

  FL_SIGNING_KEY=... python3 mobile/key.py FOLDER       writes app.pk8 and app.pem, prints the SHA-256 of the certificate"""
import datetime
import os
import pathlib
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.x509.oid import NameOID

ORDER = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551  # of the curve P-256
out, known = pathlib.Path(sys.argv[1]), pathlib.Path(__file__).with_name('CERTIFICATE')
publisher = serialization.load_pem_private_key(os.environ['FL_SIGNING_KEY'].strip().encode(), None)
seed = publisher.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
number = int.from_bytes(HKDF(hashes.SHA256(), 48, None, b'Free Library for Audiobookshelf, Android, 1').derive(seed), 'big') % (ORDER - 1) + 1
key = ec.derive_private_key(number, ec.SECP256R1())
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Free Library for Audiobookshelf')])
start = datetime.datetime(2026, 12, 1)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
        .not_valid_before(start).not_valid_after(start.replace(year=2076)).sign(key, hashes.SHA256(), ecdsa_deterministic=True))
print(mark := cert.fingerprint(hashes.SHA256()).hex())
if known.exists() and known.read_text().strip() != mark:
    sys.exit('This key gives another certificate. Installed apps would refuse the update.')
os.umask(0o077)
(out / 'app.pk8').write_bytes(key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
(out / 'app.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
