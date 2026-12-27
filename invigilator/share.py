"""A second, encrypted address for agents and owners on other computers.

The operator's own address stays on this computer, and its routes are refused here.
"""
import datetime
import ipaddress
import os
import tempfile
import threading
from pathlib import Path

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

PORT = 8443
DAYS = 7


def make_certificate(address: str) -> tuple[bytes, bytes]:
    """A self-signed certificate for one IP address. Returns (certificate, private key)."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Invigilator")])
    now = datetime.datetime.now(datetime.UTC)
    certificate = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(hours=1))
        .not_valid_after(now + datetime.timedelta(days=DAYS))
        .add_extension(x509.SubjectAlternativeName(
            [x509.IPAddress(ipaddress.ip_address(address))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256()))
    return (certificate.public_bytes(Encoding.PEM),
            key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))


def serve(app, address: str, folder: Path, port: int = PORT) -> Path:
    """Start the shared address in the background. Returns the certificate to hand out."""
    certificate, key = make_certificate(address)
    public = folder / "invigilator-cert.pem"
    public.write_bytes(certificate)
    # The library reads the key only from a file, so it is deleted as soon as it is loaded
    handle, private = tempfile.mkstemp(suffix=".pem")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(key)
        config = uvicorn.Config(app, host=address, port=port, ssl_certfile=str(public),
                                ssl_keyfile=private, lifespan="off", log_level="warning",
                                proxy_headers=False)
        config.load()
    finally:
        os.unlink(private)
    threading.Thread(target=uvicorn.Server(config).run, daemon=True).start()
    return public
