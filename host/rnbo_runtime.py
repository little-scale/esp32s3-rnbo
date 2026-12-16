# SPDX-License-Identifier: MIT
"""Runtime versions reviewed for the native Minimal Export adapter."""
import re

SUPPORTED_VERSIONS = ('1.4.4', '1.4.6')


def checked_version(header: bytes) -> str:
    matches = re.findall(rb'const char \* version = "([^"\r\n]+)";', header)
    if len(matches) != 1:
        raise ValueError('Expected one RNBO runtime version declaration')
    version = matches[0].decode('ascii', errors='replace')
    if version not in SUPPORTED_VERSIONS:
        raise ValueError('RNBO runtime ' + version + ' is not supported by this adapter; supported runtimes: '
                         + ', '.join(SUPPORTED_VERSIONS))
    return version
