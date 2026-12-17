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

from http.cookies import SimpleCookie
from urllib.parse import urlencode

import requests

from Nagstamon.servers.Generic import GenericServer


class NagiosServer(GenericServer):
    """
        object of Nagios server - when nagstamon will be able to poll various servers this
        will be useful
        As Nagios is the default server type all its methods are in GenericServer
    """

    TYPE = u'Nagios'

    def fetch_url(self, url, giveback='obj', cgi_data=None, no_auth=False, multipart=False, headers=None,
                  method=None):
        if (url == self.monitor_cgi_url + '/cmd.cgi' and cgi_data is not None and
                not no_auth and (method is None or method.upper() == 'POST')):
            result = super().fetch_url(url, giveback='raw')
            if result.error or result.status_code >= 400 or result.status_code < 0:
                return result

            if self.session:
                request = self.session.prepare_request(requests.Request('POST', url))
                cookies = SimpleCookie()
                cookies.load(request.headers.get('Cookie', ''))
                if 'NagFormId' in cookies:
                    token = cookies['NagFormId'].value
                    if isinstance(cgi_data, str):
                        cgi_data += '&' + urlencode({'nagFormId': token})
                    else:
                        cgi_data = cgi_data.copy()
                        cgi_data['nagFormId'] = token

        kwargs = dict(giveback=giveback, cgi_data=cgi_data, no_auth=no_auth,
                      multipart=multipart, headers=headers)
        if method is not None:
            kwargs['method'] = method
        return super().fetch_url(url, **kwargs)