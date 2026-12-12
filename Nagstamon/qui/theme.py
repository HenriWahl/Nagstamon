# encoding: utf-8

# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA

"""
Dark high-performance 'NOC' theme, following ISA-101 ideas:

- neutral dark surfaces, color is reserved for abnormal states
- critical states (DOWN, UNREACHABLE, CRITICAL, DISASTER) get a tinted row, a thick red
  band, a red status pill and medium weight - everything else stays muted
- every severity has its own icon shape, so color is never the only cue (WCAG 1.4.1)
- new critical events blink until they are seen (ISA-18.2 unacknowledged alarm)

All text/background pairs reach at least WCAG AA (4.5:1), bands at least 3:1.
Colors customized in Settings win over the theme defaults.

Enable with ui_theme = noc in nagstamon.conf, default is ui_theme = classic.
"""

import sys

from Nagstamon.config import conf

# surfaces and text
WINDOW = '#16171A'
SURFACE = '#1D1F23'
ROW = ('#17181C', '#1B1C21')
BORDER = '#2A2C31'
TEXT = '#E6E6E6'
TEXT_MUTED = '#9AA0A6'

# critical rows
CRITICAL_ROW = ('#3A1517', '#341316')
CRITICAL_ROW_BLINK = '#5C1416'
CRITICAL_BAND = '#FF4D4F'
CRITICAL_PILL = '#D32F2F'
CRITICAL_PILL_TEXT = '#FFFFFF'
CRITICAL_ICON = '#FF6B6D'

# accent per state for the muted rows and the status bar
ACCENT = {'DISASTER': CRITICAL_BAND,
          'DOWN': CRITICAL_BAND,
          'UNREACHABLE': CRITICAL_BAND,
          'CRITICAL': CRITICAL_BAND,
          'HIGH': '#FF9A6B',
          'AVERAGE': '#FFB26B',
          'WARNING': '#FFD75E',
          'UNKNOWN': '#FFB26B',
          'INFORMATION': '#8AB4F8',
          'OK': '#6CCB8B',
          'UP': '#6CCB8B'}

CRITICAL_STATES = frozenset(('DISASTER', 'DOWN', 'UNREACHABLE', 'CRITICAL'))

# icon shape per state, drawn by the table delegate
SHAPES = {'DOWN': 'square_x',
          'UNREACHABLE': 'square_x',
          'DISASTER': 'diamond',
          'CRITICAL': 'diamond',
          'HIGH': 'triangle',
          'AVERAGE': 'triangle',
          'WARNING': 'triangle',
          'UNKNOWN': 'ring',
          'INFORMATION': 'circle'}

# horizontal space the delegate reserves in the first column for band and icon
BAND_WIDTH = 6
ICON_SIZE = 10
FIRST_COLUMN_INDENT = BAND_WIDTH + 4 + ICON_SIZE + 6

BLINK_INTERVAL_MS = 500


def enabled():
    return str(getattr(conf, 'ui_theme', 'classic')).lower() == 'noc'


def is_critical(state):
    return state in CRITICAL_STATES


def customized(state):
    """
    color the user picked in Settings for this state, or None if it is still the default
    """
    key = f'color_{state.lower()}_background'
    value = getattr(conf, key, None)
    default = getattr(conf, f'default_{key}', None)
    if value and default and value.upper() != default.upper():
        return value
    return None


def accent(state):
    return customized(state) or ACCENT.get(state, TEXT_MUTED)


def critical_pill(state):
    return customized(state) or CRITICAL_PILL


def statusbar_style(state, inverted=False):
    """
    stylesheet for one state label of the status bar - critical states as solid red pill,
    the others as muted pill with colored text, height unchanged
    """
    if is_critical(state):
        background, color = critical_pill(state), CRITICAL_PILL_TEXT
    elif state == 'OK':
        background, color = '#1F3A2A', accent(state)
    else:
        background, color = BORDER, accent(state)
    if inverted:
        background, color = color, background
    return f'''padding-left: 6px;
               padding-right: 6px;
               border-radius: 3px;
               color: {color};
               background-color: {background};'''


def animations_allowed():
    """
    honour the Windows setting 'Animation effects' (reduced motion)
    """
    if sys.platform != 'win32':
        return True
    try:
        import ctypes
        value = ctypes.c_bool(True)
        # SPI_GETCLIENTAREAANIMATION
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0):
            return bool(value.value)
    except Exception:
        pass
    return True
