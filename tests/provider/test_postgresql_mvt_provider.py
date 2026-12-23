# =================================================================
#
# Authors: Ben Webb <bwebb@lincolninst.edu>
#
# Copyright (c) 2025 Ben Webb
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

# Needs to be run like: python3 -m pytest
# See pygeoapi/provider/postgresql.py for instructions on setting up
# test database in Docker

import os
import re
from unittest.mock import patch

from geoalchemy2 import Geometry
from pyproj import CRS, Transformer
import pytest
from shapely.geometry import Point, Polygon, box
from sqlalchemy import column, table
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from pygeoapi.provider.mvt_postgresql import MVTPostgreSQLProvider
from pygeoapi.provider.tile import ProviderTileNotFoundError

PASSWORD = os.environ.get('POSTGRESQL_PASSWORD', 'postgres')
SERVER_URL = 'http://localhost'
DATASET = 'hotosm_bdi_waterways'


@pytest.fixture()
def config():
    return {
        'name': 'MVT-postgresql',
        'type': 'tile',
        'data': {
            'host': '127.0.0.1',
            'dbname': 'test',
            'user': 'postgres',
            'password': PASSWORD,
            'search_path': ['osm', 'public']
        },
        'id_field': 'osm_id',
        'table': 'hotosm_bdi_waterways',
        'geom_field': 'foo_geom',
        'options': {
            'zoom': {
                'min': 0,
                'max': 15
            }
        },
        'format': {
            'name': 'pbf',
            'mimetype': 'application/vnd.mapbox-vector-tile'
        },
        'storage_crs': 'http://www.opengis.net/def/crs/EPSG/0/4326'
    }


def _tile_sql(tileset, z, y, x, srid=25833):
    """Compile the real tile query without reflecting a PostgreSQL table."""
    provider = MVTPostgreSQLProvider.__new__(MVTPostgreSQLProvider)
    provider.storage_crs = CRS.from_epsg(srid)
    provider.options = {'zoom': {'min': 0, 'max': 15}}
    provider.geom = 'geom'
    provider.table_model = table(
        'features', column('geom', Geometry(srid=srid))
    ).c
    provider._fields = {}
    provider._engine = None

    with patch.object(Session, 'execute') as execute:
        execute.return_value.scalar.return_value = b'tile'
        assert provider.get_tiles(tileset=tileset, z=z, y=y, x=x) == b'tile'

    query = execute.call_args.args[0]
    return str(query.compile(dialect=postgresql.dialect(),
                             compile_kwargs={'literal_binds': True}))


@pytest.mark.parametrize('srid', [3857, 4326])
@pytest.mark.parametrize('tileset, envelope', [
    ('WebMercatorQuad', 'ST_TileEnvelope(0, 0, 0)'),
    ('WorldCRS84Quad', 'ST_MakeEnvelope(-180.0, -90.0, 0.0, 90.0, 4326)')
])
def test_tile_filter_direct(srid, tileset, envelope):
    sql = _tile_sql(tileset, 0, 0, 0, srid)
    bounds = f"ST_Transform({envelope}, 'EPSG:{srid}')"
    assert f'WHERE features.geom && {bounds}' in sql


@pytest.mark.parametrize('z, y, x', [(0, 0, 0), (2, 0, 2)])
def test_tile_filter_wide_web_mercator(z, y, x):
    # This point in Norway is in both tiles. Transforming only the
    # corners misses it at z0 (collapsed envelope) and z2 (curved edge).
    half = 20037508.342789244
    size = 2 * half / 2 ** z
    tile = box(x * size - half, half - (y + 1) * size,
               (x + 1) * size - half, half - y * size)
    mercator = Transformer.from_crs(4326, 3857, always_xy=True)
    point = Point(mercator.transform(15, 66.52))
    assert tile.contains(point)
    utm = Transformer.from_crs(3857, 25833, always_xy=True)
    corners = Polygon(utm.transform(*xy) for xy in tile.exterior.coords)
    assert not corners.envelope.covers(Point(utm.transform(point.x, point.y)))

    sql = _tile_sql('WebMercatorQuad', z, y, x)
    assert 'WHERE' not in sql
    assert 'ST_AsMVTGeom(' in sql
    assert f'ST_TileEnvelope({z}, {x}, {y})' in sql


@pytest.mark.parametrize('tileset, z, y, x, latitude', [
    ('WebMercatorQuad', 3, 1, 4, 66.513261),
    ('WebMercatorQuad', 4, 3, 8, 66.52),
    ('WorldCRS84Quad', 2, 0, 4, 45.000001)
])
def test_tile_filter_curved_edge(tileset, z, y, x, latitude):
    # The southern edge reaches its lowest northing between the corners
    # at the central meridian of UTM zone 33N.
    sql = _tile_sql(tileset, z, y, x)
    match = re.search(
        r'WHERE features\.geom && ST_MakeEnvelope\(([^)]+), 25833\)', sql)
    assert match, sql
    bounds = box(*map(float, match.group(1).split(',')))
    utm = Transformer.from_crs(4326, 25833, always_xy=True)
    assert bounds.contains(Point(utm.transform(15, latitude)))


@pytest.mark.parametrize('tileset, z, y, x', [
    ('WebMercatorQuad', 1, 0, 1),  # 180 degrees
    ('WorldCRS84Quad', 0, 0, 1),  # 180 degrees
    ('WorldCRS84Quad', 1, 0, 2),  # 90 degrees
    ('WorldCRS84Quad', 2, 1, 6),  # outside the projection domain
    ('WebMercatorQuad', 3, 3, 6),  # non-finite at the equator
    ('WebMercatorQuad', 3, 4, 0),  # discontinuity across the UTM back side
    ('WebMercatorQuad', 3, 4, 7),  # self-intersecting in UTM
])
def test_tile_filter_unsafe_envelope(tileset, z, y, x):
    sql = _tile_sql(tileset, z, y, x)
    assert 'WHERE' not in sql
    assert 'ST_AsMVTGeom(' in sql
    assert "ST_AsMVT(mvtrow, 'default')" in sql


def test_metadata(config):
    """Testing query for a valid JSON object with geometry"""
    p = MVTPostgreSQLProvider(config)
    ts = 'WebMercatorQuad'

    assert p.table == 'hotosm_bdi_waterways'
    assert p.geom == 'foo_geom'
    assert p.id_field == 'osm_id'
    assert p.get_layer() == config['table']

    md = p.get_metadata(
        dataset=DATASET,
        server_url=SERVER_URL,
        layer='layer1',
        tileset=ts,
        metadata_format='json',
        title='Waterways',
        description='OpenStreetMap Waterways',
    )
    assert md['crs'] == \
        'http://www.opengis.net/def/crs/EPSG/0/3857'

    assert 'links' in md
    assert any(link['rel'].endswith('tiling-scheme') for link in md['links'])

    [tile_format,] = [link for link in md['links'] if link['rel'] == 'item']
    assert tile_format['href'].startswith(SERVER_URL)
    assert DATASET in tile_format['href']
    assert ts in tile_format['href']


def test_tile_out_of_bounds(config):
    config['options']['zoom']['min'] = 4
    config['options']['zoom']['max'] = 5

    p = MVTPostgreSQLProvider(config)

    [tileset_schema] = [
        schema for schema in p.get_tiling_schemes()
        if 'WebMercatorQuad' == schema.tileMatrixSet
    ]
    assert not p.is_in_limits(tileset_schema, 0, 0, 3)
    assert not p.is_in_limits(tileset_schema, 6, 0, 3)
    assert p.is_in_limits(tileset_schema, 5, 0, 3)


def test_get_tiling_schemes(config):
    provider = MVTPostgreSQLProvider(config)

    schemes = provider.get_tiling_schemes()
    assert any(s.tileMatrixSet == 'WebMercatorQuad' for s in schemes)
    assert any(s.tileMatrixSet == 'WorldCRS84Quad' for s in schemes)


def test_get_default_metadata_WebMercatorQuad(config):
    provider = MVTPostgreSQLProvider(config)
    ts = 'WebMercatorQuad'

    md = provider.get_default_metadata(
        dataset=DATASET,
        server_url=SERVER_URL,
        layer='layer1',
        tileset=ts,
        title='Waterways',
        description='OpenStreetMap Waterways',
        keywords=['osm', 'rivers']
    )

    assert md['tileMatrixSetURI'] == \
        'http://www.opengis.net/def/tilematrixset/OGC/1.0/WebMercatorQuad'
    assert md['crs'] == \
        'http://www.opengis.net/def/crs/EPSG/0/3857'

    assert 'links' in md
    assert any(link['rel'].endswith('tiling-scheme') for link in md['links'])

    [tile_format,] = [link for link in md['links'] if link['rel'] == 'item']
    assert tile_format['href'].startswith(SERVER_URL)
    assert DATASET in tile_format['href']
    assert ts in tile_format['href']


def test_get_default_metadata_WorldCRS84Quad(config):
    provider = MVTPostgreSQLProvider(config)
    ts = 'WorldCRS84Quad'

    md = provider.get_default_metadata(
        dataset=DATASET,
        server_url=SERVER_URL,
        layer='layer1',
        tileset=ts,
        title='Waterways',
        description='OpenStreetMap Waterways',
        keywords=['osm', 'rivers']
    )

    assert md['tileMatrixSetURI'] == \
        'http://www.opengis.net/def/tilematrixset/OGC/1.0/WorldCRS84Quad'
    assert md['crs'] == \
        'http://www.opengis.net/def/crs/OGC/1.3/CRS84'

    assert 'links' in md
    assert any(link['rel'].endswith('tiling-scheme') for link in md['links'])

    [tile_format,] = [link for link in md['links'] if link['rel'] == 'item']
    assert tile_format['href'].startswith(SERVER_URL)
    assert DATASET in tile_format['href']
    assert ts in tile_format['href']


def test_get_html_metadata_WebMercatorQuad(config):
    provider = MVTPostgreSQLProvider(config)
    title = 'Waterways'
    ts = 'WebMercatorQuad'

    md = provider.get_html_metadata(
        dataset=DATASET,
        server_url=SERVER_URL,
        layer='layer1',
        tileset=ts,
        title=title,
        description='OpenStreetMap Waterways',
        keywords=['osm', 'rivers']
    )

    assert md['id'] == DATASET
    assert md['title'] == title
    assert md['tileset'] == ts

    assert md['collections_path'].startswith(SERVER_URL)
    assert DATASET in md['collections_path']
    assert ts in md['collections_path']

    assert md['json_url'].startswith(SERVER_URL)
    assert DATASET in md['json_url']
    assert ts in md['json_url']


def test_get_html_metadata_WorldCRS84Quad(config):
    provider = MVTPostgreSQLProvider(config)
    title = 'Waterways'
    ts = 'WorldCRS84Quad'

    md = provider.get_html_metadata(
        dataset=DATASET,
        server_url=SERVER_URL,
        layer='layer1',
        tileset=ts,
        title=title,
        description='OpenStreetMap Waterways',
        keywords=['osm', 'rivers']
    )

    assert md['id'] == DATASET
    assert md['title'] == title
    assert md['tileset'] == ts

    assert md['collections_path'].startswith(SERVER_URL)
    assert DATASET in md['collections_path']
    assert ts in md['collections_path']

    assert md['json_url'].startswith(SERVER_URL)
    assert DATASET in md['json_url']
    assert ts in md['json_url']


def test_get_tiles_WebMercatorQuad(config):
    p = MVTPostgreSQLProvider(config)
    tileset = 'WebMercatorQuad'

    # Valid tile, no content
    z, x, y = 14, 10200, 10300
    tile = p.get_tiles(
        tileset=tileset,
        z=z, x=x, y=y,
    )
    assert tile is None

    # Valid tile, content
    z, x, y = 10, 595, 521
    tile = p.get_tiles(
        tileset=tileset,
        z=z, x=x, y=y,
        layer=p.get_layer()
    )
    assert isinstance(tile, bytes)
    assert len(tile) > 0

    # Layer name
    assert b'waterways' in tile
    assert b'default' not in tile

    # Feature properties
    assert b'id' in tile
    assert b'waterway' in tile
    assert b'name' in tile
    assert b'z_index' in tile

    # Tile does not exist in matrixset
    z, x, y = 1, 1000000, 1000000
    with pytest.raises(ProviderTileNotFoundError):
        p.get_tiles(
            tileset=tileset,
            z=z, x=x, y=y
        )


def test_get_tiles_WorldCRS84Quad(config):
    p = MVTPostgreSQLProvider(config)
    tileset = 'WorldCRS84Quad'

    # Valid tile, no content
    z, x, y = 14, 10200, 10300
    tile = p.get_tiles(
        tileset=tileset,
        z=z, x=x, y=y,
    )
    assert tile is None

    # Valid tile, content
    z, x, y = 9, 595, 267
    tile = p.get_tiles(
        tileset=tileset,
        z=z, x=x, y=y,
    )
    assert isinstance(tile, bytes)
    assert len(tile) > 0

    # Layer name
    assert b'waterways' not in tile
    assert b'default' in tile

    # Feature properties
    assert b'id' in tile
    assert b'waterway' in tile
    assert b'name' in tile
    assert b'z_index' in tile

    # Tile does not exist in matrixset
    z, x, y = 1, 1000000, 1000000
    with pytest.raises(ProviderTileNotFoundError):
        p.get_tiles(
            tileset=tileset,
            z=z, x=x, y=y
        )
