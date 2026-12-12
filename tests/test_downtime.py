"""
Downtime end time: the configured duration must define the end, not the 2 hours Nagios suggests
"""

import datetime

import pytest

from Nagstamon.helpers import detect_monitor_date_format, downtime_end_time

NOW = datetime.datetime(2026, 12, 11, 21, 0, 0)


@pytest.mark.parametrize('start, end, expected', [
    ('12-11-2026 21:00:00', '12-11-2026 23:00:00', '%m-%d-%Y %H:%M:%S'),   # us, December 11
    ('11-12-2026 21:00:00', '11-12-2026 23:00:00', '%d-%m-%Y %H:%M:%S'),   # euro, 11 December
    ('2026-12-11 21:00:00', '2026-12-11 23:00:00', '%Y-%m-%d %H:%M:%S'),   # iso8601
    ('2026-12-11T21:00:00', '2026-12-11T23:00:00', '%Y-%m-%dT%H:%M:%S'),   # strict-iso8601
    ('12-25-2026 21:00:00', '12-25-2026 23:00:00', '%m-%d-%Y %H:%M:%S'),   # day > 12 is unambiguous
])
def test_detect_format(start, end, expected):
    assert detect_monitor_date_format(start, end, now=NOW) == expected


def test_unknown_format_keeps_old_behaviour():
    assert detect_monitor_date_format('n/a', 'n/a', now=NOW) is None
    assert downtime_end_time('n/a', 3, 0, '%Y-%m-%d %H:%M:%S') is None


def test_end_respects_duration_beyond_two_hours():
    date_format = detect_monitor_date_format('12-11-2026 21:00:00', '12-11-2026 23:00:00', now=NOW)
    # 3 hours crosses midnight - must become December 12, not November 13
    assert downtime_end_time('12-11-2026 21:00:00', 3, 0, date_format) == '12-12-2026 00:00:00'
    assert downtime_end_time('12-11-2026 21:00:00', 48, 30, date_format) == '12-13-2026 21:30:00'


def test_euro_end_crossing_midnight():
    date_format = detect_monitor_date_format('11-12-2026 21:00:00', '11-12-2026 23:00:00', now=NOW)
    assert downtime_end_time('11-12-2026 21:00:00', 3, 0, date_format) == '12-12-2026 00:00:00'


def test_server_sends_end_time_from_dialog():
    """
    GenericServer._set_downtime() passes start/end/hours/minutes unchanged to cmd.cgi
    """
    from unittest import mock
    from Nagstamon.config import Server
    from Nagstamon.servers import create_server

    server_conf = Server()
    server_conf.name = 'nagios-downtime'
    server_conf.type = 'Nagios'
    server_conf.monitor_url = 'http://localhost/nagios'
    server_conf.monitor_cgi_url = 'http://localhost/nagios/cgi-bin'
    server_conf.use_autologin = False
    server = create_server(server_conf)
    with mock.patch.object(type(server), 'fetch_url') as fetch:
        server._set_downtime('web1', 'HTTP', 'me', 'maintenance', 1,
                             '2026-12-11 21:00:00', '2026-12-12 00:00:00', 3, 0)
    cgi_data = fetch.call_args.kwargs['cgi_data']
    assert cgi_data['cmd_typ'] == '56'
    assert cgi_data['fixed'] == 1
    assert cgi_data['end_time'] == '2026-12-12 00:00:00'
    assert cgi_data['hours'] == 3
