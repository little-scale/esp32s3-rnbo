# SPDX-License-Identifier: MIT
"""Match lores~'s constant cache comparison to its RNBO number storage type.

Only the comparison changes. Coefficient calculations, clocks and filter state
keep their exported expressions. Unknown cache forms remain byte-for-byte intact.
"""
from __future__ import annotations
import hashlib
import math
from pathlib import Path
import re
import struct

from bounded_filters import _method

LITERAL = r'[-+]?(?:(?:\d+\.\d*|\.\d+)(?:[eE][-+]?\d+)?|\d+[eE][-+]?\d+)'


def fix_lores_cache(source: bytes, *, code_mask) -> tuple[bytes, dict]:
    text = source.decode()
    masked = code_mask(text)
    replacements = []
    converted = []
    retained = []
    names = dict.fromkeys(re.findall(r'\bvoid\s+(lores_\d+)_perform\s*\(', masked))
    for name in names:
        try:
            start, end = _method(masked, name + '_perform')
        except ValueError:
            retained.append(dict(object=name, reason='unrecognised generated method'))
            continue
        body = masked[start:end]
        # This is the generated local copy of a number-typed cache. A changed
        # declaration, assignment or writeback must not receive this correction.
        cache = '__' + name + '_last_resonance'
        member = name + '_last_resonance'
        pattern = r'\bif\s*\(\s*(?P<literal>' + LITERAL + r')\s*!=\s*' + re.escape(cache) + r'\b'
        comparisons = list(re.finditer(pattern, body))
        if not comparisons:
            continue  # Signal/scalar resonance and already-fixed comparisons.
        if len(comparisons) != 1:
            retained.append(dict(object=name, reason='ambiguous resonance cache comparison'))
            continue
        comparison = comparisons[0]
        literal = comparison['literal']
        value = float(literal)
        try:
            stored = struct.unpack('f', struct.pack('f', value))[0]
        except (OverflowError, struct.error):
            stored = float('inf')
        if not math.isfinite(value) or not math.isfinite(stored):
            retained.append(dict(object=name, reason='constant outside finite Float32 range'))
            continue
        if stored == value:
            continue  # Exactly representable constants already cache correctly.
        declaration = re.findall(r'\bnumber\s+' + re.escape(member) + r'\s*;', masked)
        copy = re.findall(r'\bauto\s+' + re.escape(cache) + r'\s*=\s*this->' + re.escape(member) + r'\s*;', body)
        assignments = list(re.finditer(r'(?<![\w>])' + re.escape(cache) + r'\s*=\s*([^;]+);', body))
        # The auto initializer is also an assignment; its only other writer must
        # store precisely the literal being compared (with normal number rounding).
        values = [re.sub(r'\s+', '', m[1]) for m in assignments]
        writeback = re.findall(r'this->' + re.escape(member) + r'\s*=\s*' + re.escape(cache) + r'\s*;', body)
        condition = re.match(r'[^{};]*\)\s*\{', body[comparison.end():])
        if (len(declaration) != 1 or len(copy) != 1 or len(writeback) != 1
                or sorted(values) != sorted(['this->' + member, literal]) or not condition):
            retained.append(dict(object=name, reason='cache declaration/copy/constant writeback not recognised'))
            continue
        first = start + comparison.start('literal')
        last = start + comparison.end('literal')
        replacements.append((first, last, 'number(' + text[first:last] + ')'))
        converted.append(dict(object=name, constant=literal, comparison_type='RNBO number',
                              operation='cast only the compared constant to its cache storage type'))
    for first, last, value in sorted(replacements, reverse=True):
        text = text[:first] + value + text[last:]
    prepared = text.encode()
    return prepared, dict(name='rnbo-lores-constant-resonance-cache-v1', file='rnbo_source.h',
        input_sha256=hashlib.sha256(source).hexdigest(), prepared_sha256=hashlib.sha256(prepared).hexdigest(),
        transformer_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        converted=converted, retained=retained,
        unchanged='coefficient math, filter recurrence/state, delay storage, scheduler precision and input export')
