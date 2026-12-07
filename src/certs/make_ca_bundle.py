#!/usr/bin/env python3
"""Build src/certs/x509_crt_bundle.bin, the CA bundle the firmware uses to
verify HTTPS servers (joke, quote, trivia, news and AI provider APIs).

Usage: python3 src/certs/make_ca_bundle.py [CA_PEM_FILE]
Default input is /etc/ssl/cert.pem (macOS). Pass a Mozilla cacert.pem for a
reproducible bundle. Uses only the Python standard library.

Format (same as ESP-IDF's bundle generator, read by WiFiClientSecure):
  u16 count (big endian), then per certificate, sorted by subject DER bytes:
  u16 subject_len, u16 spki_len, subject DER, SubjectPublicKeyInfo DER.
Expired roots are left out. Rebuild once a year or when a provider changes CA.
"""
import base64
import datetime
import os
import re
import struct
import sys


def tlv(buf, pos):
    """Return (tag, start, content_start, end) of the DER element at pos."""
    tag = buf[pos]
    ln = buf[pos + 1]
    hdr = 2
    if ln & 0x80:
        n = ln & 0x7F
        ln = int.from_bytes(buf[pos + 2:pos + 2 + n], "big")
        hdr = 2 + n
    return tag, pos, pos + hdr, pos + hdr + ln


def parse(der):
    _, _, c, _ = tlv(der, 0)          # Certificate SEQUENCE
    _, _, t, _ = tlv(der, c)          # tbsCertificate SEQUENCE
    pos = t
    tag, _, _, e = tlv(der, pos)
    if tag == 0xA0:                   # explicit version
        pos = e
    fields = []
    for _ in range(6):                # serial, sigalg, issuer, validity, subject, spki
        fields.append(tlv(der, pos))
        pos = fields[-1][3]
    validity, subject, spki = fields[3], fields[4], fields[5]
    _, _, _, e = tlv(der, validity[2])          # notBefore
    tag2, _, c3, e2 = tlv(der, e)               # notAfter
    txt = der[c3:e2].decode()
    if tag2 == 0x17:                            # UTCTime has a 2 digit year
        txt = ("19" if int(txt[:2]) >= 50 else "20") + txt
    not_after = datetime.datetime.strptime(txt[:14], "%Y%m%d%H%M%S")
    return der[subject[1]:subject[3]], der[spki[1]:spki[3]], not_after


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "/etc/ssl/cert.pem"
    pem = open(src).read()
    certs = {}
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    for m in re.finditer(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", pem, re.S):
        der = base64.b64decode("".join(m.group(1).split()))
        name, spki, not_after = parse(der)
        if not_after < now:
            continue
        certs[name] = spki
    out = struct.pack(">H", len(certs))
    for name in sorted(certs):
        out += struct.pack(">HH", len(name), len(certs[name])) + name + certs[name]
    dest = os.path.join(os.path.dirname(os.path.abspath(__file__)), "x509_crt_bundle.bin")
    open(dest, "wb").write(out)
    print("%d certificates, %d bytes -> %s" % (len(certs), len(out), dest))


main()
