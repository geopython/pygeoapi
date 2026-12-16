# =================================================================
#
# Authors: Tom Kralidis <tomkralidis@gmail.com>
#          Francesco Bartoli <xbartolone@gmail.com>
#
# Copyright (c) 2026 Tom Kralidis
# Copyright (c) 2026 Francesco Bartoli
#
# Permission is hereby granted, free of charge, to any person
# obtaining a copy of this software and associated documentation
# files (the "Software"), to deal in the Software without
# restriction, including without limitation the rights to use,
# copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the
# Software is furnished to do so, subject to the following
# conditions:
#
# The above copyright notice and this permission notice shall be
# included in all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
# EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
# OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
# NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
# HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
# WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
# FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
# OTHER DEALINGS IN THE SOFTWARE.
#
# =================================================================

from datetime import datetime, date, time
from decimal import Decimal
from copy import deepcopy
from io import StringIO
from unittest import mock
import uuid
from xml.sax.saxutils import unescape

import pytest

from pygeoapi import util
from pygeoapi.api import __version__
from pygeoapi.provider import get_provider_by_type, get_provider_default
from pygeoapi.provider.base import ProviderTypeError

from ..util import get_test_file_path


@pytest.fixture()
def config():
    with open(get_test_file_path('pygeoapi-test-config.yml')) as fh:
        return util.yaml_load(fh)


@pytest.fixture()
def config_with_rules() -> dict:
    """ Returns a pygeoapi configuration with default API rules. """
    with open(get_test_file_path('pygeoapi-test-config-apirules.yml')) as fh:
        return util.yaml_load(fh)


def test_get_typed_value():
    value = util.get_typed_value('2')
    assert isinstance(value, int)

    value = util.get_typed_value('1.2')
    assert isinstance(value, float)

    value = util.get_typed_value('1.c2')
    assert isinstance(value, str)

    value = util.get_typed_value('true')
    assert isinstance(value, bool)

    value = util.get_typed_value('false')
    assert isinstance(value, bool)


@pytest.mark.parametrize('data,minified,pretty_printed', [
    [{'foo': 'bar'}, '{"foo":"bar"}', '{\n    "foo":"bar"\n}'],
    [{'foo<script>alert("hi")</script>': 'bar'},
     '{"foo&lt;script&gt;alert(\\"hi\\")&lt;/script&gt;":"bar"}',
     '{\n    "foo&lt;script&gt;alert(\\"hi\\")&lt;/script&gt;":"bar"\n}']
])
def test_to_json(data, minified, pretty_printed):
    output = util.to_json(data)
    assert output == minified
    assert util.to_json(data, pretty=True) == pretty_printed

    unescaped_output = unescape(output)
    if '&lt;' in output:
        assert '<' in unescaped_output
    if '&gt;' in output:
        assert '>' in unescaped_output


def test_yaml_load(config):
    assert isinstance(config, dict)
    with pytest.raises(FileNotFoundError):
        with open(get_test_file_path('404.yml')) as fh:
            util.yaml_load(fh)


@pytest.mark.parametrize('env,input_config,expected', [
    pytest.param({}, 'foo: something', {'foo': 'something'}, id='no-env-expansion'),  # noqa E501
    pytest.param({'FOO': 'this'}, 'foo: ${FOO}', {'foo': 'this'}),  # noqa E501
    pytest.param({'FOO': 'this'}, 'foo: the value is ${FOO}', {'foo': 'the value is this'}, id='no-need-for-yaml-tag'),  # noqa E501
    pytest.param({}, 'foo: ${FOO:-some default}', {'foo': 'some default'}),  # noqa E501
    pytest.param({'FOO': 'this', 'BAR': 'that'}, 'composite: ${FOO}:${BAR}', {'composite': 'this:that'}),  # noqa E501
    pytest.param({}, 'composite: ${FOO:-default-foo}:${BAR:-default-bar}', {'composite': 'default-foo:default-bar'}),  # noqa E501
    pytest.param(
        {
            'HOST': 'fake-host',
            'USER': 'fake',
            'PASSWORD': 'fake-pass',
            'DB': 'fake-db'
        },
        'connection: postgres://${USER}:${PASSWORD}@${HOST}:${PORT:-5432}/${DB}',  # noqa E501
        {
            'connection': 'postgres://fake:fake-pass@fake-host:5432/fake-db'
        },
        id='multiple-no-need-yaml-tag'
    ),
])
def test_yaml_load_with_env_variables(
        env: dict[str, str], input_config: str, expected):

    def mock_get_env(env_var_name):
        result = env.get(env_var_name)
        return result

    with mock.patch('pygeoapi.util.os') as mock_os:
        mock_os.getenv.side_effect = mock_get_env
        loaded_config = util.yaml_load(StringIO(input_config))
        assert loaded_config == expected


def test_str2bool():
    assert not util.str2bool(False)
    assert not util.str2bool('0')
    assert not util.str2bool('no')
    assert util.str2bool('yes')
    assert util.str2bool('1')
    assert util.str2bool(True)
    assert util.str2bool('true')
    assert util.str2bool('True')
    assert util.str2bool('TRUE')
    assert util.str2bool('tRuE')
    assert util.str2bool('on')
    assert util.str2bool('On')
    assert not util.str2bool('off')


def test_json_serial():
    d = datetime(1972, 10, 30)
    assert util.json_serial(d) == '1972-10-30T00:00:00'

    d = date(2010, 7, 31)
    assert util.json_serial(d) == '2010-07-31'

    d = time(11)
    assert util.json_serial(d) == '11:00:00'

    d = Decimal(1.0)
    assert util.json_serial(d) == 1.0

    d = uuid.UUID('12345678-1234-5678-1234-567812345678')
    assert util.json_serial(d) == '12345678-1234-5678-1234-567812345678'

    with pytest.raises(TypeError):
        util.json_serial('foo')


def test_mimetype():
    assert util.get_mimetype('file.xml') == 'application/xml'
    assert util.get_mimetype('file.yml') == 'text/plain'
    assert util.get_mimetype('file.yaml') == 'text/plain'


def test_get_breadcrumbs():
    path = '/dataset/model-run/forecast-hour/variable.grib2'
    breadcrumbs = util.get_breadcrumbs(path)

    assert len(breadcrumbs) == 5
    assert breadcrumbs[3]['href'] == 'dataset/model-run/forecast-hour'


def test_path_basename():
    assert util.get_path_basename('/path/to/file.txt') == 'file.txt'
    assert util.get_path_basename('/path/to/dir') == 'dir'


def test_filter_dict_by_key_value(config):
    collections = util.filter_dict_by_key_value(config['resources'],
                                                'type', 'collection')
    assert len(collections) == 10

    notfound = util.filter_dict_by_key_value(config['resources'],
                                             'type', 'foo')

    assert len(notfound) == 0


def test_get_provider_by_type(config):
    p = get_provider_by_type(config['resources']['obs']['providers'],
                             'feature')

    assert isinstance(p, dict)
    assert p['type'] == 'feature'
    assert p['name'] == 'CSV'

    with pytest.raises(ProviderTypeError):
        p = get_provider_by_type(config['resources']['obs']['providers'],
                                 'something-else')


def test_get_provider_default(config):
    pd = get_provider_default(config['resources']['obs']['providers'])

    assert pd['type'] == 'feature'
    assert pd['name'] == 'CSV'

    pd = get_provider_default(config['resources']['obs']['providers'])


def test_read_data():
    data = util.read_data(get_test_file_path('pygeoapi-test-config.yml'))

    assert isinstance(data, bytes)


@pytest.mark.parametrize('dirname', ['httpdata', 's3cache'])
def test_read_data_local_path_with_url_like_prefix(tmp_path, monkeypatch,
                                                   dirname):
    (tmp_path / dirname).mkdir()
    (tmp_path / dirname / 'data.txt').write_bytes(b'local')
    monkeypatch.chdir(tmp_path)

    assert util.read_data(f'{dirname}/data.txt') == b'local'


def test_read_data_url():
    response = mock.MagicMock()
    response.__enter__.return_value.read.return_value = b'remote'
    with mock.patch('pygeoapi.util.urlopen',
                    return_value=response) as urlopen:
        assert util.read_data('https://example.org/data.txt') == b'remote'
    urlopen.assert_called_once_with('https://example.org/data.txt')


def test_url_join():
    f = util.url_join
    assert f('http://localhost:5000') == 'http://localhost:5000'
    assert f('http://localhost:5000/') == 'http://localhost:5000'
    assert f('http://localhost:5000', '') == 'http://localhost:5000'
    assert f('http://localhost:5000/', '') == 'http://localhost:5000'
    assert f('http://localhost:5000/', '/') == 'http://localhost:5000'
    assert f('http://localhost:5000/api', '/') == 'http://localhost:5000/api'
    assert f('http://localhost:5000/api', '/v0') == 'http://localhost:5000/api/v0'  # noqa
    assert f('http://localhost:5000/api', '/v0/') == 'http://localhost:5000/api/v0'  # noqa
    assert f('http://localhost:5000', 'api', 'v0') == 'http://localhost:5000/api/v0'  # noqa


def test_get_base_url(config, config_with_rules):
    assert util.get_base_url(config) == 'http://localhost:5000'
    assert util.get_base_url(config_with_rules) == 'http://localhost:5000/api/v0'  # noqa


def test_get_api_rules(config, config_with_rules):
    # Test unset/default rules
    rules = util.get_api_rules(config)
    assert not rules.strict_slashes
    assert not rules.url_prefix
    assert rules.api_version == __version__
    assert rules.version_header == ''
    assert rules.get_url_prefix() == ''
    assert rules.response_headers == {}

    # Test configured rules
    rules = util.get_api_rules(config_with_rules)
    assert rules.strict_slashes
    assert rules.url_prefix
    assert rules.api_version == __version__
    assert rules.version_header == 'X-API-Version'
    assert rules.response_headers == {'X-API-Version': __version__}

    # Test specific version override
    config_changed = deepcopy(config_with_rules)
    config_changed['server']['api_rules']['api_version'] = '1.2.3'
    rules = util.get_api_rules(config_changed)
    assert rules.api_version == '1.2.3'
    assert rules.get_url_prefix() == 'v1'
    assert rules.get_url_prefix('flask') == '/v1'
    assert rules.get_url_prefix('starlette') == '/v1'
    assert rules.get_url_prefix('django') == r'^v1/'

    # Test prefix without version
    config_changed = deepcopy(config_with_rules)
    config_changed['server']['api_rules']['url_prefix'] = 'test'
    rules = util.get_api_rules(config_changed)
    assert rules.get_url_prefix() == 'test'
    assert rules.get_url_prefix('flask') == '/test'
    assert rules.get_url_prefix('starlette') == '/test'
    assert rules.get_url_prefix('django') == r'^test/'


def test_prefetcher():
    prefetcher = util.UrlPrefetcher()
    assert prefetcher.get_headers('bad_url') == {}
    # URL below will redirect once
    url = 'https://github.com/geopython/pygeoapi/raw/4a18393662583e53b8c7d591130246d9cd2c3f3f/pygeoapi/static/img/pygeoapi.png'  # noqa
    headers = prefetcher.get_headers(url)
    length = int(headers.get('content-length', 0))
    assert length > 0
    # Test without redirect
    headers = prefetcher.get_headers(url, allow_redirects=False)
    assert headers.get('content-length') in (0, '0', None)
    assert headers.get('content-type') != 'image/png'
    # Test using redirect location from header
    headers = prefetcher.get_headers(headers['location'])
    assert int(headers.get('content-length', 0)) == length
    assert headers.get('content-type') == 'image/png'


def test_get_choice_from_headers():
    _headers = {
        'accept': 'text/html;q=0.5,application/ld+json',
        'accept-encoding': 'deflate;q=0.5,gzip'
    }

    # Test various capitalizations
    assert util.get_choice_from_headers(_headers, 'accept-language') is None
    assert util.get_choice_from_headers(
        {**_headers, 'accept-language': 'en;q=0.8,de;q=0.6,fr;q=0.4'},
        'accept-language') == 'en'
    assert util.get_choice_from_headers(
        {**_headers, 'Accept-Language': 'en;q=0.8,de'},
        'accept-language') == 'de'
    assert util.get_choice_from_headers(
        {**_headers, 'Accept-Language': 'en,de'}, 'accept-language') == 'en'
    assert util.get_choice_from_headers(
        {**_headers, 'ACCEPT-LANGUAGE': 'en;q=0.8,de;q=0.2,fr'},
        'accept-language') == 'fr'
    assert util.get_choice_from_headers(
        {**_headers, 'accept-language': 'en_US'}, 'accept-language') == 'en_US'

    assert util.get_choice_from_headers(_headers, 'accept-encoding') == 'gzip'
    assert util.get_choice_from_headers(_headers,
                                        'accept') == 'application/ld+json'
    assert util.get_choice_from_headers(
        {'accept-language': 'en_US', 'accept': '*/*'}, 'accept') == '*/*'


def test_get_choice_from_headers_drops_q_zero():
    # RFC 9110, section 12.4.2: q=0 means "not acceptable"
    _headers = {'accept': 'image/png;q=0,application/json;q=0.5'}

    assert util.get_choice_from_headers(
        _headers, 'accept', all=True) == ['application/json']
    assert util.get_choice_from_headers(
        {'accept': 'image/png;q=0'}, 'accept') is None
    assert util.get_choice_from_headers(
        {'accept': 'image/png;q=0'}, 'accept', all=True) == []


@pytest.mark.parametrize('url,allow_internal,result', [
    ['http://127.0.0.1/test', False, False],
    ['http://169.254.169.254', False, False],
    ['ftp://169.254.169.254', False, False],
    ['http://100.100.100.200', False, False],
    ['http://100.64.0.1', False, False],
    ['http://127.0.0.1/test', True, True],
    ['http://192.168.0.12/test', False, False],
    ['http://192.168.0.12/test', True, True],
    ['http://169.254.0.11/test', False, False],
    ['http://169.254.0.11/test', True, True],
    ['http://0.0.0.0/test', True, True],
    ['http://0.0.0.0/test', False, False],
    ['http://localhost:5000/test', False, False],
    ['http://localhost:5000/test', True, True],
    ['https://pygeoapi.io', False, True],
    ['https://pygeoapi.io', True, True]
])
def test_is_request_allowed(url, allow_internal, result):
    assert util.is_request_allowed(url, allow_internal) is result


@pytest.mark.parametrize('value,format_,result', [
    ['2000-11-11T11:33:31Z', '%Y-%m-%dT%H:%M:%SZ', '2000-11-11T11:33:31Z'],
    [datetime(2000, 11, 11, 11, 33, 31), '%Y-%m-%dT%H:%M:%SZ', '2000-11-11T11:33:31Z']  # noqa
])
def test_format_datetime(value, format_, result):
    assert util.format_datetime(value, format_) == result


@pytest.mark.parametrize('start,end,result', [
    ['2000-11-11T11:33:31Z', None, '0:00:00'],
    [datetime(2000, 11, 11, 11, 33, 31), None, '0:00:00'],
    ['2000-11-11T11:33:31Z', '2000-11-11T11:34:33Z', '0:01:02'],
    [datetime(2000, 11, 11, 11, 33, 31), datetime(2000, 11, 11, 11, 34, 33), '0:01:02'],  # noqa
    [datetime(2000, 11, 11, 11, 33, 31), '2000-11-11T11:34:33Z', '0:01:02'],
    ['2000-11-11T11:33:31Z', datetime(2000, 11, 11, 11, 34, 33), '0:01:02']
])
def test_format_duration(start, end, result):
    assert util.format_duration(start, end) == result
