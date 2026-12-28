"""Let a Linux build find the PC's trusted root certificates.

The build's OpenSSL looks where Ubuntu keeps them; other distributions keep them elsewhere.
"""

import os
import sys

_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",  # Debian, Ubuntu, Arch
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",  # Fedora
    "/etc/pki/tls/certs/ca-bundle.crt",  # older Fedora
    "/etc/ssl/ca-bundle.pem",  # openSUSE
    "/etc/ssl/cert.pem",  # Alpine and others
)

if sys.platform != "win32" and not os.environ.get("SSL_CERT_FILE"):
    _found = next((path for path in _BUNDLES if os.path.isfile(path)), None)
    if _found:
        os.environ["SSL_CERT_FILE"] = _found
