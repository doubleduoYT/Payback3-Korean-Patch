"""APK signing (JAR v1 + APK Signature Scheme v2) and v2 verification.

Implemented in pure Python on top of ``cryptography`` so that the patch tool
works on Linux, Windows and Termux without the Android SDK.  The key created
by :func:`ensure_test_key` is a *test* key for personal sideloading only.
"""

from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import io
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.serialization import pkcs7, pkcs12
from cryptography.x509.oid import NameOID

from . import __version__
from .apkzip import Entry, write_apk

V2_BLOCK_ID = 0x7109871A
SIG_RSA_PKCS1_SHA256 = 0x0103
APK_SIG_BLOCK_MAGIC = b"APK Sig Block 42"
CHUNK = 1024 * 1024
CREATED_BY = f"pb3kpatch {__version__}"


class SigningError(Exception):
    pass


@dataclass
class SigningKey:
    private_key: rsa.RSAPrivateKey
    certificate: x509.Certificate

    @property
    def cert_der(self) -> bytes:
        return self.certificate.public_bytes(serialization.Encoding.DER)

    @property
    def public_key_der(self) -> bytes:
        return self.certificate.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)

    def sha256_fingerprint(self) -> str:
        return hashlib.sha256(self.cert_der).hexdigest()


def default_key_dir() -> Path:
    return Path.home() / ".pb3kpatch" / "test-key"


def ensure_test_key(directory: Path | None = None) -> SigningKey:
    """Load the local test key, creating it on first use (never committed)."""
    directory = directory or default_key_dir()
    key_path, cert_path = directory / "key.pem", directory / "cert.pem"
    if key_path.exists() and cert_path.exists():
        return load_pem_key(key_path, cert_path)
    directory.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "Payback3 Korean Patch local test key"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "HGSoft (unofficial fan patch)"),
    ])
    now = _dt.datetime(2026, 1, 1, tzinfo=_dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + _dt.timedelta(days=365 * 30))
            .sign(key, hashes.SHA256()))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    try:
        key_path.chmod(0o600)
    except OSError:
        pass
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return SigningKey(key, cert)


def load_pem_key(key_path: Path, cert_path: Path, password: bytes | None = None) -> SigningKey:
    key = serialization.load_pem_private_key(Path(key_path).read_bytes(), password)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise SigningError("only RSA keys are supported")
    cert = x509.load_pem_x509_certificate(Path(cert_path).read_bytes())
    return SigningKey(key, cert)


def load_pkcs12(path: Path, password: bytes | None) -> SigningKey:
    key, cert, _ = pkcs12.load_key_and_certificates(Path(path).read_bytes(), password)
    if not isinstance(key, rsa.RSAPrivateKey) or cert is None:
        raise SigningError("PKCS#12 keystore must contain an RSA key and certificate")
    return SigningKey(key, cert)


# --------------------------------------------------------------------------- v1

def _manifest_section(name: str, digest_b64: str) -> bytes:
    def wrap(line: str) -> bytes:
        raw = line.encode("utf-8")
        out = [raw[:72]]
        raw = raw[72:]
        while raw:
            out.append(b" " + raw[:71])
            raw = raw[71:]
        return b"\r\n".join(out) + b"\r\n"
    return wrap(f"Name: {name}") + wrap(f"SHA-256-Digest: {digest_b64}") + b"\r\n"


def v1_signature_entries(entries: list[Entry], key: SigningKey) -> list[Entry]:
    header = f"Manifest-Version: 1.0\r\nCreated-By: {CREATED_BY}\r\n\r\n".encode()
    sections = []
    for e in sorted(entries, key=lambda x: x.name):
        if e.name.endswith("/"):
            continue
        d = base64.b64encode(hashlib.sha256(e.data).digest()).decode()
        sections.append((e.name, _manifest_section(e.name, d)))
    mf = header + b"".join(s for _, s in sections)

    def b64sha(data: bytes) -> str:
        return base64.b64encode(hashlib.sha256(data).digest()).decode()

    sf = io.BytesIO()
    sf.write(b"Signature-Version: 1.0\r\n")
    sf.write(f"Created-By: {CREATED_BY}\r\n".encode())
    sf.write(f"SHA-256-Digest-Manifest: {b64sha(mf)}\r\n".encode())
    sf.write(f"SHA-256-Digest-Manifest-Main-Attributes: {b64sha(header)}\r\n".encode())
    sf.write(b"X-Android-APK-Signed: 2\r\n\r\n")
    for name, sec in sections:
        sf.write(_manifest_section(name, b64sha(sec)))
    sf_bytes = sf.getvalue()

    sig = (pkcs7.PKCS7SignatureBuilder().set_data(sf_bytes)
           .add_signer(key.certificate, key.private_key, hashes.SHA256())
           .sign(serialization.Encoding.DER,
                 [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.NoAttributes]))
    return [
        Entry.from_bytes("META-INF/MANIFEST.MF", mf, True),
        Entry.from_bytes("META-INF/HGKOPATCH.SF", sf_bytes, True),
        Entry.from_bytes("META-INF/HGKOPATCH.RSA", sig, True),
    ]


# --------------------------------------------------------------------------- v2

def _lp(data: bytes) -> bytes:
    return struct.pack("<I", len(data)) + data


def _content_digest(sections: list[bytes]) -> bytes:
    chunk_digests = []
    for sec in sections:
        for i in range(0, len(sec), CHUNK):
            chunk = sec[i:i + CHUNK]
            chunk_digests.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(chunk)) + chunk).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunk_digests)) + b"".join(chunk_digests)).digest()


def _locate_eocd(apk: bytes) -> int:
    pos = apk.rfind(b"PK\x05\x06", max(0, len(apk) - 65557))
    if pos < 0:
        raise SigningError("end of central directory not found")
    return pos


def v2_sign(apk: bytes, key: SigningKey) -> bytes:
    eocd_off = _locate_eocd(apk)
    cd_off, = struct.unpack_from("<I", apk, eocd_off + 16)
    contents, cd, eocd = apk[:cd_off], apk[cd_off:eocd_off], apk[eocd_off:]
    digest = _content_digest([contents, cd, eocd])

    digests = _lp(_lp(struct.pack("<I", SIG_RSA_PKCS1_SHA256) + _lp(digest)))
    certs = _lp(_lp(key.cert_der))
    signed_data = digests + certs + _lp(b"")
    signature = key.private_key.sign(signed_data, padding.PKCS1v15(), hashes.SHA256())
    signer = _lp(signed_data) + _lp(_lp(struct.pack("<I", SIG_RSA_PKCS1_SHA256) + _lp(signature))) \
        + _lp(key.public_key_der)
    value = _lp(_lp(signer))
    pair = struct.pack("<QI", 4 + len(value), V2_BLOCK_ID) + value
    size = len(pair) + 8 + 16
    block = struct.pack("<Q", size) + pair + struct.pack("<Q", size) + APK_SIG_BLOCK_MAGIC

    new_eocd = bytearray(eocd)
    struct.pack_into("<I", new_eocd, 16, cd_off + len(block))
    return contents + block + cd + bytes(new_eocd)


def _read_lp(buf: bytes, off: int) -> tuple[bytes, int]:
    n, = struct.unpack_from("<I", buf, off)
    start = off + 4
    if start + n > len(buf):
        raise SigningError("truncated length-prefixed field")
    return buf[start:start + n], start + n


def v2_verify(apk: bytes) -> dict:
    """Verify the v2 signature. Returns signer info or raises SigningError."""
    eocd_off = _locate_eocd(apk)
    cd_off, = struct.unpack_from("<I", apk, eocd_off + 16)
    if apk[cd_off - 16:cd_off] != APK_SIG_BLOCK_MAGIC:
        raise SigningError("APK Signing Block not found")
    size, = struct.unpack_from("<Q", apk, cd_off - 24)
    block_start = cd_off - size - 8
    if struct.unpack_from("<Q", apk, block_start)[0] != size:
        raise SigningError("APK Signing Block size mismatch")
    pos, end = block_start + 8, cd_off - 24
    v2 = None
    while pos < end:
        plen, pid = struct.unpack_from("<QI", apk, pos)
        if pid == V2_BLOCK_ID:
            v2 = apk[pos + 12:pos + 8 + plen]
        pos += 8 + plen
    if v2 is None:
        raise SigningError("no v2 signature in signing block")

    signers, _ = _read_lp(v2, 0)
    signer, _ = _read_lp(signers, 0)
    signed_data, o = _read_lp(signer, 0)
    sigs, o = _read_lp(signer, o)
    pub_der, _ = _read_lp(signer, o)
    sig_entry, _ = _read_lp(sigs, 0)
    alg, = struct.unpack_from("<I", sig_entry, 0)
    signature, _ = _read_lp(sig_entry, 4)
    if alg != SIG_RSA_PKCS1_SHA256:
        raise SigningError(f"unsupported signature algorithm 0x{alg:04x}")
    pub = serialization.load_der_public_key(pub_der)
    try:
        pub.verify(signature, signed_data, padding.PKCS1v15(), hashes.SHA256())
    except Exception as exc:  # cryptography raises InvalidSignature
        raise SigningError("v2 signature does not verify") from exc

    digests, o = _read_lp(signed_data, 0)
    certs, _ = _read_lp(signed_data, o)
    d_entry, _ = _read_lp(digests, 0)
    expected, _ = _read_lp(d_entry, 4)
    cert_der, _ = _read_lp(certs, 0)

    eocd = bytearray(apk[eocd_off:])
    struct.pack_into("<I", eocd, 16, block_start)
    actual = _content_digest([apk[:block_start], apk[cd_off:eocd_off], bytes(eocd)])
    if actual != expected:
        raise SigningError("v2 content digest mismatch (APK modified after signing)")
    cert = x509.load_der_x509_certificate(cert_der)
    if cert.public_key().public_bytes(serialization.Encoding.DER,
                                      serialization.PublicFormat.SubjectPublicKeyInfo) != pub_der:
        raise SigningError("certificate does not match signer public key")
    return {"scheme": "v2", "cert_sha256": hashlib.sha256(cert_der).hexdigest(),
            "subject": cert.subject.rfc4514_string()}


def v1_verify(apk: bytes) -> dict:
    """Check v1 manifest digests and the PKCS#7 signature over the .SF file."""
    with zipfile.ZipFile(io.BytesIO(apk)) as zf:
        names = zf.namelist()
        sfs = [n for n in names if n.startswith("META-INF/") and n.upper().endswith(".SF")]
        if "META-INF/MANIFEST.MF" not in names or len(sfs) != 1:
            raise SigningError("v1 signature files missing")
        mf = zf.read("META-INF/MANIFEST.MF").decode("utf-8")
        sf = zf.read(sfs[0])
        rsa_name = sfs[0][:-3] + ".RSA"
        sig = zf.read(rsa_name)
        entries = {}
        for section in mf.replace("\r\n ", "").split("\r\n\r\n")[1:]:
            fields = dict(line.split(": ", 1) for line in section.split("\r\n") if line)
            if "Name" in fields:
                entries[fields["Name"]] = fields["SHA-256-Digest"]
        for n in names:
            if n.endswith("/") or n.startswith("META-INF/") and (n == "META-INF/MANIFEST.MF" or n in (sfs[0], rsa_name)):
                continue
            want = entries.get(n)
            got = base64.b64encode(hashlib.sha256(zf.read(n)).digest()).decode()
            if want != got:
                raise SigningError(f"v1 digest mismatch for {n}")
    certs = pkcs7.load_der_pkcs7_certificates(sig)
    # Verify the RSA signature over the .SF (NoAttributes => signature over content).
    from cryptography.hazmat.primitives.serialization.pkcs7 import load_der_pkcs7_certificates  # noqa
    signature = _extract_pkcs7_signature(sig)
    certs[0].public_key().verify(signature, sf, padding.PKCS1v15(), hashes.SHA256())
    return {"scheme": "v1", "cert_sha256": hashlib.sha256(
        certs[0].public_bytes(serialization.Encoding.DER)).hexdigest()}


def _extract_pkcs7_signature(der: bytes) -> bytes:
    """Return the last OCTET STRING of a SignedData blob (the signer's signature)."""
    last = None
    i = 0
    while i < len(der):
        tag = der[i]
        ln = der[i + 1]
        hl = 2
        if ln & 0x80:
            nb = ln & 0x7F
            ln = int.from_bytes(der[i + 2:i + 2 + nb], "big")
            hl = 2 + nb
        if tag in (0x30, 0x31, 0xA0, 0xA1) or tag == 0xA0:
            i += hl  # descend into constructed types
            continue
        if tag == 0x04 and ln >= 128:
            last = der[i + hl:i + hl + ln]
        i += hl + ln
    if last is None:
        raise SigningError("signature not found in PKCS#7 block")
    return last


def sign_entries(entries: list[Entry], key: SigningKey) -> bytes:
    """Strip old signatures, add v1 files, align, then apply the v2 signature."""
    from .apkzip import is_signature_file
    body = [e for e in entries if not is_signature_file(e.name)]
    signed = body + v1_signature_entries(body, key)
    return v2_sign(write_apk(signed), key)
