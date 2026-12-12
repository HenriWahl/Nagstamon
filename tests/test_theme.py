"""
tests for the dark NOC theme helpers - pure logic, no Qt needed
"""

import importlib.util
from pathlib import Path

from Nagstamon.config import conf

# load theme.py on its own - importing the Nagstamon.qui package would start the whole GUI,
# including server polling with the configuration of the user running the tests
_spec = importlib.util.spec_from_file_location(
    'nagstamon_theme', Path(__file__).parent.parent / 'Nagstamon' / 'qui' / 'theme.py')
theme = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(theme)


def contrast(a, b):
    def luminance(color):
        channels = [int(color.lstrip('#')[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_critical_states():
    for state in ('DOWN', 'UNREACHABLE', 'CRITICAL', 'DISASTER'):
        assert theme.is_critical(state)
    for state in ('WARNING', 'UNKNOWN', 'INFORMATION', 'OK', 'UP', 'HIGH', 'AVERAGE'):
        assert not theme.is_critical(state)


def test_every_alert_state_has_a_shape_and_critical_differs_from_others():
    for state in ('DOWN', 'UNREACHABLE', 'CRITICAL', 'WARNING', 'UNKNOWN'):
        assert state in theme.SHAPES
    non_critical = {theme.SHAPES[s] for s in ('WARNING', 'UNKNOWN', 'INFORMATION')}
    assert theme.SHAPES['CRITICAL'] not in non_critical
    assert theme.SHAPES['DOWN'] not in non_critical


def test_wcag_aa_contrast():
    for row in theme.ROW:
        assert contrast(theme.TEXT, row) >= 4.5
        assert contrast(theme.TEXT_MUTED, row) >= 4.5
        for state in ('WARNING', 'UNKNOWN', 'INFORMATION'):
            assert contrast(theme.ACCENT[state], row) >= 4.5
        # non-text band
        assert contrast(theme.CRITICAL_BAND, row) >= 3
    for row in theme.CRITICAL_ROW + (theme.CRITICAL_ROW_BLINK,):
        assert contrast(theme.TEXT, row) >= 4.5
    assert contrast(theme.CRITICAL_PILL_TEXT, theme.CRITICAL_PILL) >= 4.5


def test_customized_color_wins(monkeypatch):
    monkeypatch.setattr(conf, 'color_critical_background', conf.default_color_critical_background)
    assert theme.critical_pill('CRITICAL') == theme.CRITICAL_PILL
    monkeypatch.setattr(conf, 'color_critical_background', '#123456')
    assert theme.critical_pill('CRITICAL') == '#123456'
    assert theme.accent('CRITICAL') == '#123456'


def test_theme_switch(monkeypatch):
    monkeypatch.setattr(conf, 'ui_theme', 'classic')
    assert not theme.enabled()
    monkeypatch.setattr(conf, 'ui_theme', 'NOC')
    assert theme.enabled()
