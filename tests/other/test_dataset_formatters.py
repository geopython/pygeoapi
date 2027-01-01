# =================================================================
#
# Authors: Tom Kralidis <tomkralidis@gmail.com>
#
# Copyright (c) 2026 Tom Kralidis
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

from pygeoapi.formatter.base import BaseFormatter
from pygeoapi.util import (extend_format_enum, get_dataset_formatters,
                           iter_alternate_formatters, select_formatter)


class _Override(BaseFormatter):
    """Stand-in for a collection formatter that replaces a built-in."""

    def __init__(self, formatter_def):
        super().__init__(formatter_def)
        self.f = formatter_def['f']
        self.mimetype = formatter_def['mimetype']
        self.marker = formatter_def['marker']

    def write(self, options=None, data=None):
        return self.marker


def _install_overrides(monkeypatch):
    import pygeoapi.plugin as plugin
    import pygeoapi.util as util

    real_load = plugin.load_plugin

    def load_plugin(plugin_type, plugin_def):
        if plugin_def['name'].startswith('tests.override.'):
            return _Override(plugin_def)
        return real_load(plugin_type, plugin_def)

    monkeypatch.setattr(plugin, 'load_plugin', load_plugin)
    monkeypatch.setattr(util, 'load_plugin', load_plugin)


def _feature_dataset(formatters=None):
    dataset = {
        'providers': [{'type': 'feature', 'name': 'CSV'}]
    }
    if formatters is not None:
        dataset['formatters'] = formatters
    return dataset


def test_builtin_formatter_keeps_display_title():
    formatters = get_dataset_formatters(_feature_dataset())

    assert list(formatters) == ['csv']
    assert formatters['csv'].title == 'CSV'
    assert formatters['csv'].f == 'csv'


def test_collection_formatter_replaces_builtin_of_same_format(monkeypatch):
    # https://github.com/geopython/pygeoapi/issues/2512
    _install_overrides(monkeypatch)
    formatters = get_dataset_formatters(_feature_dataset([
        {
            'name': 'tests.override.csv',
            'f': 'csv',
            'mimetype': 'text/csv; charset=utf-8',
            'marker': 'custom-csv'
        },
        {
            'name': 'tests.override.json',
            'f': 'json',
            'mimetype': 'application/geo+json',
            'marker': 'custom-json'
        }
    ]))

    # One entry per request format: the override replaces the default
    # instead of sitting beside it under a different key.
    assert list(formatters) == ['csv', 'json']
    assert formatters['csv'].marker == 'custom-csv'
    # Built-in display casing is kept for the link title.
    assert formatters['csv'].title == 'CSV'
    # A format with no built-in title keeps the formatter name.
    assert formatters['json'].title == 'tests.override.json'

    selected = select_formatter(formatters, 'csv')
    assert selected.marker == 'custom-csv'
    assert select_formatter(formatters, 'json').marker == 'custom-json'
    assert select_formatter(formatters, 'CSV') is selected


def test_alternate_links_skip_formats_already_offered(monkeypatch):
    _install_overrides(monkeypatch)
    formatters = get_dataset_formatters(_feature_dataset([
        {
            'name': 'tests.override.csv',
            'f': 'csv',
            'mimetype': 'text/csv; charset=utf-8',
            'marker': 'custom-csv'
        },
        {
            'name': 'tests.override.json',
            'f': 'json',
            'mimetype': 'application/geo+json',
            'marker': 'custom-json'
        }
    ]))

    links = [{
        'rel': 'alternate',
        'title': f'This document as {value.title}',
        'href': f'/collections/obs/items?f={value.f}',
        'type': value.mimetype
    } for value in iter_alternate_formatters(formatters)]

    assert links == [{
        'rel': 'alternate',
        'title': 'This document as CSV',
        'href': '/collections/obs/items?f=csv',
        'type': 'text/csv; charset=utf-8'
    }]
    assert [link['title'] for link in links].count('This document as CSV') == 1
    assert not any(link['href'].endswith('f=json') for link in links)


def test_format_enum_lists_each_format_once(monkeypatch):
    _install_overrides(monkeypatch)
    formatters = get_dataset_formatters(_feature_dataset([
        {
            'name': 'tests.override.csv',
            'f': 'csv',
            'mimetype': 'text/csv; charset=utf-8',
            'marker': 'custom-csv'
        },
        {
            'name': 'tests.override.extra',
            'f': 'geojsonl',
            'mimetype': 'application/geo+json-seq',
            'marker': 'extra'
        }
    ]))

    enum = extend_format_enum(['json', 'html', 'jsonld'], formatters)

    assert enum == ['json', 'html', 'jsonld', 'csv', 'geojsonl']
    assert enum.count('csv') == 1


def test_coverage_collection_has_no_builtin_item_formatter():
    formatters = get_dataset_formatters({
        'providers': [{'type': 'coverage', 'name': 'rasterio'}]
    })

    assert formatters == {}
