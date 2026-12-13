# SPDX-License-Identifier: MIT
"""Max/Studio selection names; the compiler and player retain their existing ABI."""
from host.profiles import LEGACY, checked

XIAO_NATIVE16 = 'xiao-16000-256-v1'
AMOLED_NATIVE16 = 'amoled-16000-256-v1'
_DEFAULT_BOARD = object()


def resolve(identity=LEGACY, board=_DEFAULT_BOARD):
    native_board = {XIAO_NATIVE16:'xiao', AMOLED_NATIVE16:'amoled'}.get(identity) if isinstance(identity,str) else None
    profile = checked('voice-pe-16000-256-v1' if native_board else identity)
    if board is _DEFAULT_BOARD:
        board = native_board or ('xiao' if profile['sample_rate'] == 44100 else 'voice-pe')
    if board not in profile['boards'] or (native_board and board != native_board):
        raise ValueError('Board and audio profile do not match')
    return dict(profile, board=board)
