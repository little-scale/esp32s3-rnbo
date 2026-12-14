# SPDX-License-Identifier: MIT
"""Opt-in Wi-Fi credentials for fresh installs, private to this computer."""
import json
import os
from pathlib import Path
import stat
import tempfile
import threading


def credentials(ssid, password):
    if (type(ssid) is not str or type(password) is not str or '\0' in ssid + password
            or not 1 <= len(ssid.encode('utf-8')) <= 32
            or len(password.encode('utf-8')) not in (0, *range(8, 64))):
        raise ValueError('Use a network name up to 32 bytes and a password of 8–63 bytes, or choose an open network')
    return dict(ssid=ssid, password=password)


class InstallWifiStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def _check_path(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('Saved installation Wi-Fi cannot use a symbolic link')

    def _read(self):
        self._check_path()
        try:
            descriptor = os.open(self.path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        except FileNotFoundError:
            return None
        with os.fdopen(descriptor, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 4096:
                raise ValueError('Saved installation Wi-Fi must be a private, bounded file')
            try:
                value = json.loads(stream.read(4097))
                if type(value) is not dict or set(value) != {'version', 'ssid', 'password'} or type(value['version']) is not int or value['version'] != 1:
                    raise ValueError()
                return credentials(value['ssid'], value['password'])
            except (ValueError, UnicodeError, KeyError):
                raise ValueError('Saved installation Wi-Fi is invalid; it was not overwritten') from None

    def get(self):
        with self.lock:
            value = self._read()
            if value is None:
                raise ValueError('Save a Wi-Fi setup on this computer before enabling automatic setup')
            return value

    def public(self):
        with self.lock:
            value = self._read()
            return dict(configured=value is not None, ssid=value['ssid'] if value else '',
                        open_network=value is not None and value['password'] == '')

    def save(self, data):
        if (type(data) is not dict or set(data) != {'ssid', 'password', 'keep_password'}
                or type(data['keep_password']) is not bool):
            raise ValueError('Choose a network name and password for fresh installations')
        with self.lock:
            previous = self._read()
            password = data['password']
            if data['keep_password']:
                if previous is None or data['ssid'] != previous['ssid'] or password != '':
                    raise ValueError('A saved password can only be kept for the same network')
                password = previous['password']
            value = credentials(data['ssid'], password)
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.path.parent.chmod(0o700)
            descriptor, temporary = tempfile.mkstemp(prefix='.install-wifi-', dir=self.path.parent)
            try:
                with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                    os.fchmod(stream.fileno(), 0o600)
                    json.dump(dict(version=1, **value), stream, ensure_ascii=False, separators=(',', ':'))
                    stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
                self._check_path()
                os.replace(temporary, self.path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
            return self.public()

    def forget(self):
        with self.lock:
            self._check_path()
            self.path.unlink(missing_ok=True)
            return self.public()
