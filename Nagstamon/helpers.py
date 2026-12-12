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

import datetime
import dateutil.parser
import getpass
from glob import glob
import os
from urllib.parse import quote

import psutil
from pathlib import Path
import platform
import re
import subprocess
import sys
import traceback
import webbrowser

# import md5 for centreon url autologin encoding
from hashlib import md5

from Nagstamon.config import (AppInfo,
                              conf,
                              OS,
                              OS_MACOS)

# states needed for gravity comparison for notification and Generic.py
STATES = ['UP',
          'UNKNOWN',
          'INFORMATION',
          'WARNING',
          'AVERAGE',
          'HIGH',
          'CRITICAL',
          'DISASTER',
          'UNREACHABLE',
          'DOWN']

# sound at the moment is only available for these states
STATES_SOUND = ['WARNING',
                'CRITICAL',
                'DOWN']


USER_AGENT = f'{AppInfo.NAME}/{AppInfo.VERSION}/{platform.system()}'


def is_translated_by_rosetta():
    """
    Tell if this process runs under Rosetta, which means an Intel build was started on an
    Apple Silicon Mac. It works, but slower and with subtle Qt differences, and users end
    up debugging problems which are really just the wrong download - see
    https://github.com/HenriWahl/Nagstamon/issues/1055
    """
    if OS != OS_MACOS:
        return False
    try:
        # sysctl.proc_translated is 1 while running translated, 0 natively and missing
        # on Macs which have no Rosetta at all
        return subprocess.run(['sysctl', '-n', 'sysctl.proc_translated'],
                              capture_output=True,
                              text=True,
                              check=False).stdout.strip() == '1'
    except OSError:
        return False


def get_architecture():
    """
    Architecture this instance runs on, with a hint if it is being translated
    """
    if is_translated_by_rosetta():
        return f'{platform.machine()} (translated by Rosetta)'
    return platform.machine()

# store default sounds as buffers to avoid https://github.com/HenriWahl/Nagstamon/issues/578
# meanwhile used as backup copy in case they had been deleted by macOS
# https://github.com/HenriWahl/Nagstamon/issues/578
class ResourceFiles(dict):
    """
    Care about vanished resource files in macOS pyinstaller temp folder
    """
    def check(self, resource_file):
        if not os.path.exists(resource_file):
            # pyinstaller temp folder seems to be emptied completely after a while
            # so the directories containing the resources have to be recreated too
            os.makedirs(os.path.dirname(resource_file), exist_ok=True)
            # write cached content of resource file back onto disk
            with open(resource_file, mode='wb') as file:
                file.write(self[resource_file])


# store default sounds as buffers to avoid https://github.com/HenriWahl/Nagstamon/issues/578
# meanwhile used as backup copy in case they had been deleted by macOS
# https://github.com/HenriWahl/Nagstamon/issues/578
class FilesDict(dict):
    """
    Care about vanished files in macOS pyinstaller temp folder
    """
    def __init__(self, files_path):
        # after becoming a dict load given media files from given path
        super().__init__()
        self.read_dir(files_path)

    def read_dir(self, files_path):
        """
        Read media files into contained dict
        :param files_path:
        :return:
        """
        for suffix in ('*.wav', '*.svg'):
            for filename in glob('{0}{1}{2}'.format(files_path, os.sep, suffix)):
                with open(filename, mode='rb') as file:
                    # macOS sometines cleans up the /var/folders-something-path used by the onefile created by pyinstaller
                    # this backup dict allows to recreate the needed default files
                    # madness at least... but works
                    self.update({filename: file.read()})

    def __getitem__(self, key):
        """
        Overwrite commont __getitem__ method of dict to restore files on macOS
        :param key:
        :return:
        """
        if OS == OS_MACOS:
            if not os.path.exists(key):
                # pyinstaller temp folder seems to be emptied completely after a while
                # so the directories containing the resources have to be recreated too
                os.makedirs(os.path.dirname(key), exist_ok=True)
                # write cached content of resource file back onto disk
                with open(key, mode='wb') as file:
                    file.write(dict.__getitem__(self, key))
        # looks strange but the filename is all the caller expects here
        return key


def get_duration(timestring):
    """
    calculates the duration (delta) from an ISO8601 time string until now and returns a
    human friendly string - used by the Prometheus and the Alertmanager server

    Args:
        timestring (string): An ISO8601 time string

    Returns:
        string: A time string in human readable format, empty if the given time string is
                missing or unparseable - not every implementation delivers all timestamps
    """
    if not timestring:
        return ""
    try:
        time_object = dateutil.parser.parse(timestring)
    except (ValueError, OverflowError, TypeError):
        return ""
    duration = datetime.datetime.now(datetime.timezone.utc) - time_object
    hour = int(duration.seconds / 3600)
    minute = int(duration.seconds % 3600 / 60)
    second = int(duration.seconds % 60)
    if duration.days > 0:
        return "%sd %sh %02dm %02ds" % (duration.days, hour, minute, second)
    if hour > 0:
        return "%sh %02dm %02ds" % (hour, minute, second)
    if minute > 0:
        return "%02dm %02ds" % (minute, second)
    return "%02ds" % (second)


def detect_from_labels(labels, config_label_list, default_value="", list_delimiter=","):
    """
    Returns the value of the first label of config_label_list which exists in labels -
    used by the Prometheus and the Alertmanager server to find host and service names

    Args:
        labels (dict): The labels of an alert
        config_label_list (str): A delimiter separated list of label names
        default_value (str, optional): The value to return if there was no match
        list_delimiter (str, optional): The delimiter of config_label_list

    Returns:
        str: The value of the matched label or default_value if there was no match
    """
    result = default_value
    for each_label in config_label_list.split(list_delimiter):
        if each_label in labels:
            result = labels.get(each_label)
            break
    return result


def not_empty(x):
    '''
    tiny helper function for BeautifulSoup in server Generic.py to filter text elements
    '''
    return bool(x.replace('&nbsp;', '').strip())


def is_found_by_re(string, pattern, reverse):
    """
    helper for context menu actions in context menu - hosts and services might be filtered out
    also useful for services and hosts and status information
    """
    pattern = re.compile(pattern)
    if len(pattern.findall(string)) > 0:
        if str(reverse) == "True":
            return False
        else:
            return True
    else:
        if str(reverse) == "True":
            return True
        else:
            return False


def host_is_filtered_out_by_re(host, conf=None):
    """
    helper for applying RE filters in Generic.GetStatus()
    """
    try:
        if conf.re_host_enabled is True:
            return is_found_by_re(host, conf.re_host_pattern, conf.re_host_reverse)
        # if RE are disabled return True because host is not filtered
        return False
    except Exception:
        traceback.print_exc(file=sys.stdout)


def service_is_filtered_out_by_re(service, conf=None):
    """
    helper for applying RE filters in Generic.GetStatus()
    """
    try:
        if conf.re_service_enabled is True:
            return is_found_by_re(service, conf.re_service_pattern, conf.re_service_reverse)
        # if RE are disabled return True because host is not filtered
        return False
    except Exception:
        traceback.print_exc(file=sys.stdout)


def status_information_is_filtered_out_by_re(status_information, conf=None):
    """
    helper for applying RE filters in Generic.GetStatus()
    """
    try:
        if conf.re_status_information_enabled is True:
            return is_found_by_re(status_information, conf.re_status_information_pattern, conf.re_status_information_reverse)
        # if RE are disabled return True because host is not filtered
        return False
    except Exception:
        traceback.print_exc(file=sys.stdout)

def duration_is_filtered_out_by_re(duration, conf=None):
    """
    helper for applying RE filters in Generic.GetStatus()
    """
    try:
        if conf.re_duration_enabled is True:
            return is_found_by_re(duration, conf.re_duration_pattern, conf.re_duration_reverse)
        # if RE are disabled return True because host is not filtered
        return False
    except Exception:
        traceback.print_exc(file=sys.stdout)

def attempt_is_filtered_out_by_re(attempt, conf=None):
    """
    helper for applying RE filters in Generic.GetStatus()
    """
    try:
        if conf.re_attempt_enabled is True:
            return is_found_by_re(attempt, conf.re_attempt_pattern, conf.re_attempt_reverse)
        # if RE are disabled return True because host is not filtered
        return False
    except Exception:
        traceback.print_exc(file=sys.stdout)

def groups_is_filtered_out_by_re(groups, conf=None):
    """
    helper for applying RE filters in Generic.GetStatus()
    """
    try:
        if conf.re_groups_enabled is True:
            return is_found_by_re(groups, conf.re_groups_pattern, conf.re_groups_reverse)
        # if RE are disabled return True because host is not filtered
        return False
    except Exception:
        traceback.print_exc(file=sys.stdout)

def criticality_is_filtered_out_by_re(criticality, conf=None):
    """
    helper for applying RE filters in Generic.GetStatus()
    """
    try:
        if conf.re_criticality_enabled is True:
            return is_found_by_re(criticality, conf.re_criticality_pattern, conf.re_criticality_reverse)
        # if RE are disabled return True because host is not filtered
        return False
    except Exception:
        traceback.print_exc(file=sys.stdout)


def human_readable_duration_from_seconds(seconds):
    """
    convert seconds given by Opsview to the form Nagios gives them
    like 70d 3h 34m 34s
    """
    timedelta = str(datetime.timedelta(seconds=int(seconds)))
    try:
        if timedelta.find("day") == -1:
            hms = timedelta.split(":")
            if len(hms) == 1:
                return "%02sh" % (hms[0])
            elif len(hms) == 2:
                return "%02sm %02ss" % (hms[1], hms[2])
            else:
                return "%sh %02sm %02ss" % (hms[0], hms[1], hms[2])
        else:
            # waste is waste - does anyone need it?
            days, waste, hms = str(timedelta).split(" ")
            hms = hms.split(":")
            return "%sd %sh %02sm %02ss" % (days, hms[0], hms[1], hms[2])
    except Exception:
        traceback.print_exc(file=sys.stdout)
        # in case of any error return seconds we got
        return seconds


def human_readable_duration_from_timestamp(timestamp):
    """
    Thruk server supplies timestamp of latest state change which
    has to be subtracted from .now()
    """
    try:
        td = datetime.datetime.now() - datetime.datetime.fromtimestamp(int(timestamp))
        h = int(td.seconds / 3600)
        m = int(td.seconds % 3600 / 60)
        s = int(td.seconds % 60)
        if td.days > 0:
            return "%sd %sh %02dm %02ds" % (td.days, h, m, s)
        elif h > 0:
            return "%sh %02dm %02ds" % (h, m, s)
        elif m > 0:
            return "%02dm %02ds" % (m, s)
        else:
            return "%02ds" % (s)
    except Exception:
        traceback.print_exc(file=sys.stdout)


# unified machine-readable date might go back to module Actions
def machine_sortable_date(raw):
    """
    Try to compute machine-readable date for all types of monitor servers
    """
    # dictionary for duration date string components
    d = {'M': 0, 'w': 0, 'd': 0, 'h': 0, 'm': 0, 's': 0}

    # if for some reason the value is empty/none make it compatible: 0s
    if raw is None:
        raw = '0s'

    # Checkmk style - added new variants in 1.4.x, based on abbreviations with spaces :-(
    if ('-' in raw and ':' in raw) or\
            ('sec' in raw or 'min' in raw or 'hrs' in raw or 'days' in raw or\
             ' s' in raw or ' m' in raw or ' h' in raw or ' d' in raw):
        # check_mk has different formats - if duration takes too long it changes its scheme
        if '-' in raw and ':' in raw:
            datepart, timepart = raw.split(' ')
            # need to convert years into months for later comparison
            Y, M, D = datepart.split('-')
            d['M'] = int(Y) * 12 + int(M)
            d['d'] = int(D)
            # time does not need to be changed
            h, m, s = timepart.split(':')
            d['h'], d['m'], d['s'] = int(h), int(m), int(s)
            del datepart, timepart, Y, M, D, h, m, s
        else:
            # recalculate a timedelta of the given value
            if 'sec' in raw or ' s' in raw:
                d['s'] = raw.split(' ')[0].split('.')[0]
                delta = datetime.datetime.now() - datetime.timedelta(seconds=int(d['s']))
            elif 'min' in raw or ' m' in raw:
                d['m'] = raw.split(' ')[0].split('.')[0]
                delta = datetime.datetime.now() - datetime.timedelta(minutes=int(d['m']))
            elif 'hrs' in raw or ' h' in raw:
                d['h'] = raw.split(' ')[0]
                delta = datetime.datetime.now() - datetime.timedelta(hours=int(d['h']))
            elif 'days' in raw or ' d' in raw:
                d['d'] = raw.split(' ')[0]
                delta = datetime.datetime.now() - datetime.timedelta(days=int(d['d']))
            else:
                delta = datetime.datetime.now()

            Y, M, d['d'], d['h'], d['m'], d['s'] = delta.strftime('%Y %m %d %H %M %S').split(' ')
            # need to convert years into months for later comparison
            d['M'] = int(Y) * 12 + int(M)

        # int-ify d
        for i in d:
            # workaround to make values negative to fix Checkmk's different order
            d[i] = -int(d[i])
    else:
        # strip and replace necessary for Nagios duration values,
        # split components of duration into dictionary
        for c in raw.strip().replace('  ', ' ').split(' '):
            number, period = c[0:-1], c[-1]
            # attempt to be more robust in case of https://github.com/HenriWahl/Nagstamon/issues/405
            try:
                d[period] = int(number)
            except:
                d[period] = 0
            del number, period

    # convert collected duration data components into seconds for being comparable
    return 16934400 * d['M'] + 604800 * d['w'] + 86400 * d['d'] + 3600 * d['h'] + 60 * d['m'] + d['s']


def md5ify(string):
    """
    makes something md5y of a given username or password for Centreon web interface access
    """
    return md5(string).hexdigest()


def lock_config_folder(folder):
    '''
    Locks the config folder by writing a PID file into it.
    The lock is relative to user name and system's boot time.
    Returns True on success, False when lock failed

    Return True too if there is any locking error - if no locking ins possible it might run as well
    This is also the case if some setup uses the nagstamon.config directory which most probably
    will be read-only
    '''
    pid_file_path = os.path.join(folder, 'nagstamon.pid')

    try:
        # Open the file for rw or create a new one if missing
        if os.path.exists(pid_file_path):
            mode = 'r+t'
        else:
            mode = 'wt'

        with open(pid_file_path, mode, newline=None) as pid_file:
            currrent_pid = os.getpid()
            current_boot_time = int(psutil.boot_time())
            current_user_name = getpass.getuser().replace('@', '_').strip()

            pid = None
            boot_time = None
            user_name = None
            if mode.startswith('r'):
                try:
                    process_info = pid_file.readline().strip().split('@')
                    pid = int(process_info[0])
                    boot_time = int(process_info[1])
                    user_name = process_info[2].strip()
                except(ValueError, IndexError):
                    pass

            if pid is not None and boot_time is not None and user_name is not None:
                # Found a pid stored in the pid file, check if its still running
                if boot_time == current_boot_time and user_name == current_user_name and psutil.pid_exists(pid):
                    return False

            pid_file.seek(0)
            pid_file.truncate()
            pid_file.write('{}@{}@{}'.format(currrent_pid, current_boot_time, current_user_name))
    except Exception as error:
        print(error)

    return True


# the following functions are used for sorted() in sort_data_array()
def compare_host(item):
    return item.lower()


def compare_service(item):
    return item.lower()


def compare_status(item):
    return STATES.index(item)


def compare_last_check(item):
    return machine_sortable_date(item)


def compare_duration(item):
    return machine_sortable_date(item)


def compare_attempt(item):
    return item


def compare_status_information(item):
    return item.lower()


def webbrowser_open(url):
    """
        decide if default or custom browser is used for various tasks
        used by almost all
    """
    if conf.use_default_browser:
        webbrowser.open(url)
    else:
        webbrowser.get('{0} %s &'.format(conf.custom_browser)).open(url)


def get_distro():
    """
    replacement for platform.dist() which is deprecated and not available anymore since Python 3.8
    read content of /etc/os-release and return it - all relevant distros should deliver this file
    on older Python platform.dist still can be used and even should be on Debian 8 with Python 3.4
    :return:
    """
    if sys.version_info > (3,7):
        os_release_file = Path('/etc/os-release')
        if os_release_file.exists() and (os_release_file.is_file() or os_release_file.is_symlink()):
            os_release_dict = {}
            for line in os_release_file.read_text().splitlines():
                if not line.startswith('#'):
                    try: key, value = line.split('=', 1)
                    except ValueError: continue
                    else: os_release_dict[key] = value.strip('"').strip("'")
            # Since CentOS Linux got retired by Red Hat, there are various RHEL derivatives/clones; flow is:
            # CentOS Stream -> Red Hat Enterprise Linux -> (AlmaLinux, EuroLinux, Oracle Linux, Rocky Linux)
            # Goal of this hack is to rule them all as Red Hat Enterprise Linux, the baseline distribution.
            if re.search(r'^platform:el\d+$', os_release_dict.get('PLATFORM_ID', 'unknown')):
                os_release_dict['ID'] = 'rhel'
                os_release_dict['VERSION_ID'] = os_release_dict.get('VERSION_ID', 'unknown').split('.', 1)[0]
                os_release_dict['NAME'] = 'Red Hat Enterprise Linux'
            return (os_release_dict.get('ID').lower(),
                    os_release_dict.get('VERSION_ID', 'unknown').lower(),
                    os_release_dict.get('NAME').lower())
        else:
            return '', '', ''
    else:
        # fix for non-working build on Debian<10
        dist_name, dist_version, dist_id = platform.dist()
        return dist_name.lower(), dist_version, dist_id


def urlify(string):
    """
    return a string that fulfills requirements for URLs
    exclude several chars
    """
    return quote(string, ":/=?&@+")


# depending on column different functions have to be used
# 0 + 1 are column "Hosts", 1 + 2 are column "Service" due to extra font flag pictograms
SORT_COLUMNS_FUNCTIONS = {0: compare_host,
        1: compare_host,
        2: compare_service,
        3: compare_service,
        4: compare_status,
        5: compare_last_check,
        6: compare_duration,
        7: compare_attempt,
        8: compare_status_information,
        9: compare_status_information}


# date formats of the Nagios/Icinga CGIs (date_format = us, euro, iso8601, strict-iso8601)
MONITOR_DATE_FORMATS = ('%m-%d-%Y %H:%M:%S',
                        '%d-%m-%Y %H:%M:%S',
                        '%Y-%m-%d %H:%M:%S',
                        '%Y-%m-%dT%H:%M:%S')


def detect_monitor_date_format(start, end=None, now=None):
    """
    find the date format used by the monitor in the start/end strings it suggested for a
    downtime - us and euro both parse days up to 12, so the reading of start closest to now wins
    returns the format string or None
    """
    if now is None:
        now = datetime.datetime.now()
    candidates = []
    for date_format in MONITOR_DATE_FORMATS:
        try:
            start_time = datetime.datetime.strptime(start.strip(), date_format)
            if end is not None and datetime.datetime.strptime(end.strip(), date_format) < start_time:
                continue
        except (ValueError, AttributeError):
            continue
        candidates.append((abs((start_time - now).total_seconds()), date_format))
    if not candidates:
        return None
    return min(candidates)[1]


def downtime_end_time(start, hours, minutes, date_format):
    """
    end of a downtime starting at start lasting hours and minutes, in the monitor date format
    returns None if start does not match the format
    """
    try:
        start_time = datetime.datetime.strptime(start.strip(), date_format)
    except (ValueError, AttributeError, TypeError):
        return None
    return (start_time + datetime.timedelta(hours=int(hours), minutes=int(minutes))).strftime(date_format)
