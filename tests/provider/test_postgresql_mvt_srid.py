# =================================================================
#
# Authors: Youcef ADDA <youcef.geodesien@gmail.com>
#
# Copyright (c) 2026 Youcef ADDA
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

# Unit tests for MVTPostgreSQLProvider SRID handling (no live database).

from unittest import mock

from geoalchemy2 import Geometry
import pyproj
import pytest
from sqlalchemy import Column, Integer, String
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import declarative_base

from pygeoapi.crs import get_crs, get_srid
from pygeoapi.provider.mvt_postgresql import MVTPostgreSQLProvider

Base = declarative_base()


class DummyTable(Base):
    __tablename__ = 'dummy'
    id = Column(Integer, primary_key=True)
    name = Column(String)
    geom = Column(Geometry('GEOMETRY'))


def _make_provider(storage_crs):
    provider = MVTPostgreSQLProvider.__new__(MVTPostgreSQLProvider)
    provider.table = 'dummy'
    provider.table_model = DummyTable
    provider.id_field = 'id'
    provider.geom = 'geom'
    provider._fields = {}
    provider.storage_crs = storage_crs
    provider.options = {'zoom': {'min': 0, 'max': 15}}
    provider._engine = mock.MagicMock()
    provider.get_fields()
    return provider


def _compile_tile_query(provider, tileset):
    captured = {}

    class FakeSession:
        def __init__(self, engine):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, statement):
            captured['query'] = statement
            result = mock.MagicMock()
            result.scalar.return_value = b'tile'
            return result

    with mock.patch('pygeoapi.provider.mvt_postgresql.Session', FakeSession):
        provider.get_tiles(layer='dummy', tileset=tileset, z=1, y=0, x=0)

    return captured['query'].compile(dialect=postgresql.dialect())


@pytest.mark.parametrize(
    'storage_crs_uri, tileset, expected_storage_srid, expected_out_srid',
    [
        (
            'http://www.opengis.net/def/crs/EPSG/0/25832',
            'WebMercatorQuad',
            25832,
            3857,
        ),
        (
            'http://www.opengis.net/def/crs/EPSG/0/25832',
            'WorldCRS84Quad',
            25832,
            4326,
        ),
        (
            'http://www.opengis.net/def/crs/OGC/1.3/CRS84',
            'WebMercatorQuad',
            4326,
            3857,
        ),
        (
            'http://www.opengis.net/def/crs/EPSG/0/2154',
            'WorldCRS84Quad',
            2154,
            4326,
        ),
    ],
)
def test_get_tiles_uses_integer_srid(
    storage_crs_uri, tileset, expected_storage_srid, expected_out_srid
):
    provider = _make_provider(get_crs(storage_crs_uri))
    compiled = _compile_tile_query(provider, tileset)

    assert compiled.params['ST_Transform_1'] == expected_out_srid
    assert type(compiled.params['ST_Transform_1']) is int
    assert compiled.params['ST_Transform_2'] == expected_out_srid
    assert type(compiled.params['ST_Transform_2']) is int
    assert compiled.params['ST_Transform_3'] == expected_storage_srid
    assert type(compiled.params['ST_Transform_3']) is int


def test_get_tiles_falls_back_to_crs_string_when_srid_is_none():
    custom_crs = pyproj.CRS.from_proj4(
        '+proj=lcc +lat_1=33 +lat_2=45 +lat_0=39 +lon_0=-96 '
        '+x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs'
    )
    assert get_srid(custom_crs) is None

    provider = _make_provider(custom_crs)
    compiled = _compile_tile_query(provider, 'WebMercatorQuad')

    assert compiled.params['ST_Transform_1'] == 3857
    assert type(compiled.params['ST_Transform_1']) is int
    assert compiled.params['ST_Transform_2'] == 3857
    assert type(compiled.params['ST_Transform_2']) is int
    assert compiled.params['ST_Transform_3'] == custom_crs.to_string()
    assert isinstance(compiled.params['ST_Transform_3'], str)


def test_get_tiles_out_crs_falls_back_to_string_when_srid_is_none():
    provider = _make_provider(
        get_crs('http://www.opengis.net/def/crs/EPSG/0/25832')
    )
    with mock.patch(
        'pygeoapi.provider.mvt_postgresql.get_srid', return_value=None
    ):
        compiled = _compile_tile_query(provider, 'WebMercatorQuad')

    assert compiled.params['ST_Transform_1'] == 'EPSG:3857'
    assert compiled.params['ST_Transform_2'] == 'EPSG:3857'
    assert compiled.params['ST_Transform_3'] == 'EPSG:25832'
