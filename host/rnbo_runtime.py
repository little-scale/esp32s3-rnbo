# SPDX-License-Identifier: MIT
"""Advisory runtime baseline; actual source/ABI checks decide compatibility."""
import re

REVIEWED_VERSIONS = ('1.4.4', '1.4.6')
MINIMUM_VERSION = '1.4.4'


def checked_version(header: bytes) -> str:
    matches = re.findall(rb'const char \* version = "([^"\r\n]+)";', header)
    if len(matches) != 1:
        raise ValueError('Expected one RNBO runtime version declaration')
    version = matches[0].decode('ascii', errors='replace')
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?',version):
        raise ValueError('Malformed RNBO runtime version: ' + version)
    return version


def version_warnings(version: str) -> list[str]:
    if version in REVIEWED_VERSIONS:
        return []
    core = tuple(int(part) for part in version.split('-')[0].split('+')[0].split('.'))
    minimum = tuple(int(part) for part in MINIMUM_VERSION.split('.'))
    if core < minimum or core == minimum and '-' in version:
        detail = 'is below the recommended minimum ' + MINIMUM_VERSION
    else:
        detail = 'has not been reviewed with this adapter'
    return ['RNBO runtime ' + version + ' ' + detail
            + '; attempting the build with source, compiler and ABI compatibility checks.']
