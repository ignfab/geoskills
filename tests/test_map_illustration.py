"""Actual lightweight map files, bounded raster reads and explicit HTML dependencies."""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from skill_examples import skill_dir, run_example

ROOT = Path(__file__).resolve().parents[1]
SKILL = skill_dir('map-illustration')


class IllustrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name in ['geopandas', 'matplotlib', 'folium', 'PIL']:
            if importlib.util.find_spec(name) is None:
                raise unittest.SkipTest('Map illustration tests need geopandas, matplotlib, folium and Pillow')
        import geopandas as gpd
        cls.gpd = gpd
        spec = importlib.util.spec_from_file_location('render_vector', SKILL/'scripts/render_vector.py')
        cls.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.helper)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.frame = self.gpd.read_file(ROOT/'tests/data/admin_units_synthetic.geojson')
        self.frame['indicator'] = [0, 10, None]
        self.frame['secret'] = 'DO_NOT_EXPORT_THIS'
        self.kwargs = dict(crs=2154, title='Synthetic study areas', source_note='Source: synthetic fixture; not real data')

    def test_static_png_svg_pdf_keep_values_geometry_and_dimensions(self):
        from PIL import Image
        import numpy as np
        from geopandas.testing import assert_geodataframe_equal
        original = self.frame.copy(deep=True)
        report = self.helper.illustrate(self.frame, self.root/'static', column='indicator', units='units',
                                       formats=('png', 'svg', 'pdf'), **self.kwargs)
        image = Image.open(self.root/'static/map.png').convert('RGB')
        self.assertEqual(image.size, (1400, 1000))
        self.assertGreater(np.count_nonzero(np.any(np.asarray(image) < 220, axis=2)), 10000)
        self.assertIn('<svg', (self.root/'static/map.svg').read_text())
        self.assertTrue((self.root/'static/map.pdf').read_bytes().startswith(b'%PDF'))
        self.assertEqual(report['range'], [0, 10])
        self.assertEqual(report['null_values'], 1)
        self.assertEqual(report['features'], 3)
        self.assertEqual(report['display_crs'], 'EPSG:2154')
        self.assertEqual(report['visual_check'], 'not performed by helper')
        self.assertEqual(json.loads((self.root/'static/report.json').read_text()), report)
        assert_geodataframe_equal(self.frame, original)

    def test_html_selects_properties_escapes_text_and_declares_assets(self):
        self.frame.loc[0, 'label'] = '<script>alert(1)</script>'
        report = self.helper.illustrate(self.frame, self.root/'web', formats=('html',),
                                       tooltip=('unit_id', 'label'), **self.kwargs)
        markup = (self.root/'web/map.html').read_text()
        self.assertNotIn('DO_NOT_EXPORT_THIS', markup)
        self.assertNotIn('<script>alert(1)</script>', markup)
        self.assertIn('001', markup)
        assets = re.findall(r'(?:src|href)="(https://[^\"]+)"', markup)
        self.assertEqual(set(assets), set(report['html']['external_assets']))
        self.assertEqual(len(assets), 2)
        self.assertFalse(report['html']['offline'])
        self.assertEqual(report['html']['tooltip_fields'], ['unit_id', 'label'])
        self.assertNotIn('tileLayer(', markup)
        self.assertEqual(report['html']['data_crs'], 'EPSG:4326')
        self.assertEqual(report['html']['display_crs'], 'EPSG:3857')
        self.assertEqual(report['display_crs'], 'EPSG:3857')

    def test_uniform_html_does_not_require_matplotlib(self):
        with patch.dict(sys.modules, {'matplotlib': None}):
            report = self.helper.illustrate(self.frame, self.root/'web', formats=('html',), **self.kwargs)
        self.assertNotIn('matplotlib', report['versions'])

    def test_small_island_is_not_hidden_by_the_scale_bar(self):
        from PIL import Image
        import numpy as np
        frame = self.gpd.read_file(ROOT/'tests/data/admin_units_synthetic.geojson')
        self.helper.illustrate(frame, self.root/'island', column='population', units='synthetic people', **self.kwargs)
        # Only the tiny third polygon has the maximum-value yellow, apart from the colourbar.
        pixels = np.asarray(Image.open(self.root/'island/map.png').convert('RGB'))[:900, :1100]
        yellow = (pixels[:,:,0] > 220) & (pixels[:,:,1] > 200) & (pixels[:,:,2] < 80)
        self.assertGreaterEqual(int(yellow.sum()), 10)

    def test_static_preserves_geographic_or_utm_crs(self):
        from geopandas.testing import assert_geodataframe_equal
        from PIL import Image
        for crs in (4326, 32631):
            with self.subTest(crs=crs):
                frame = self.frame.to_crs(crs)
                original = frame.copy(deep=True)
                output = self.root / str(crs)
                report = self.helper.illustrate(frame, output, title='Native CRS', source_note='Synthetic fixture')
                self.assertEqual(report['display_crs'], f'EPSG:{crs}')
                self.assertEqual(report['bounds'], frame.total_bounds.tolist())
                with Image.open(output/'map.png') as rendered:
                    self.assertEqual(rendered.size, (1400, 1000))
                if crs == 4326:
                    self.assertIsNone(report['scale_bar'])
                    self.assertIn('angular', report['scale_bar_note'])
                else:
                    self.assertGreater(report['scale_bar']['length_m'], 0)
                assert_geodataframe_equal(frame, original)

    def test_custom_foot_crs_scale_is_converted_to_metres(self):
        from pyproj import CRS
        target = CRS.from_proj4('+proj=tmerc +lat_0=48.85 +lon_0=2.35 +k=1 +x_0=0 +y_0=0 +ellps=GRS80 +units=us-ft +type=crs')
        self.assertIsNone(target.to_epsg())
        report = self.helper.illustrate(self.frame, self.root/'feet', crs=target.to_wkt(),
                                       title='Custom feet', source_note='Synthetic fixture', formats=('svg',))
        self.assertEqual(CRS.from_user_input(report['display_crs']), target)
        scale = report['scale_bar']
        self.assertAlmostEqual(scale['metres_per_unit'], 1200/3937)
        self.assertAlmostEqual(scale['length_m'], scale['length_crs_units'] * 1200/3937)
        self.assertIn(f"{scale['length_m']:g} m", (self.root/'feet/map.svg').read_text())

    def test_invalid_inputs_and_existing_outputs_fail(self):
        for change in ({'column': 'absent', 'units': 'm'}, {'column': 'label', 'units': 'm'},
                       {'column': 'indicator'}, {'tooltip': ('secret_missing',)},
                       {'crs': 4978}, {'formats': ('jpeg',)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.helper.illustrate(self.frame, self.root/'bad', **(self.kwargs | change))
            self.assertFalse((self.root/'bad').exists())
        for frame in (self.frame.iloc[:0], self.frame.set_crs(None, allow_override=True),
                      self.frame.assign(indicator=float('inf')), self.frame.assign(indicator=float('nan'))):
            with self.assertRaises(ValueError):
                self.helper.illustrate(frame, self.root/'bad', column='indicator', units='m', **self.kwargs)
        target = self.root/'existing'
        target.mkdir()
        sentinel = target/'keep.txt'
        sentinel.write_text('keep')
        with self.assertRaises(ValueError):
            self.helper.illustrate(self.frame, target, **self.kwargs)
        self.assertEqual(sentinel.read_text(), 'keep')

    def test_cli_preserves_input_bytes_and_emits_only_requested_format(self):
        source = ROOT/'tests/data/admin_units_synthetic.geojson'
        before = source.read_bytes()
        result = subprocess.run([sys.executable, str(SKILL/'scripts/render_vector.py'), str(source),
                                 str(self.root/'cli'), '--crs', 'EPSG:2154', '--title', 'Test map',
                                 '--source-note', 'Source: synthetic fixture'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(p.name for p in (self.root/'cli').iterdir()), {'map.png', 'report.json'})
        self.assertEqual(source.read_bytes(), before)

    def test_raster_recipe_bounds_resolution_and_preserves_nodata(self):
        if importlib.util.find_spec('rasterio') is None:
            self.skipTest('Raster preview needs rasterio')
        import rasterio
        from rasterio.transform import from_origin
        import numpy as np
        source = self.root/'terrain.tif'
        data = np.full((20, 2800), 100, dtype='float32')
        data[:, :20] = -9999
        with rasterio.open(source, 'w', driver='GTiff', width=2800, height=20, count=1,
                           dtype='float32', crs='EPSG:2154', nodata=-9999,
                           transform=from_origin(650000, 6860020, 1, 1)) as dst:
            dst.write(data, 1)
        before = source.read_bytes()
        result = run_example('map-illustration/references/python-rendering.md', '## Bounded raster preview',
                             {'raster_path': source, 'output_png': self.root/'raster.png',
                              'title': 'Synthetic terrain', 'unit_label': 'Elevation (m)'})
        self.assertEqual(result['values'].shape, (10, 1400))
        self.assertTrue(result['values'].mask[:, :10].all())
        self.assertEqual(set(result['values'].compressed()), {100})
        self.assertEqual(source.read_bytes(), before)


class ScaleBarAndAspectTests(unittest.TestCase):
    """A metre bar only where grid distances are ground metres; true shapes in degrees."""

    @classmethod
    def setUpClass(cls):
        missing = [name for name in ('geopandas', 'matplotlib', 'PIL') if importlib.util.find_spec(name) is None]
        if missing:
            raise unittest.SkipTest('Scale-bar and aspect tests need ' + ', '.join(missing))
        import geopandas as gpd
        cls.gpd = gpd
        spec = importlib.util.spec_from_file_location('render_vector', SKILL/'scripts/render_vector.py')
        cls.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.helper)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        # Synthetic polygons near 2° E, 48° N, in EPSG:4326.
        self.frame = self.gpd.read_file(ROOT/'tests/data/admin_units_synthetic.geojson')

    def render(self, name, crs, formats=('png',)):
        return self.helper.illustrate(self.frame, self.root/name, crs=crs, title='Synthetic areas',
                                      source_note='Source: synthetic fixture', formats=formats)

    def drawn_aspect(self, name):
        """Width/height of the pixels in the uniform feature colour #237a8a."""
        import numpy as np
        from PIL import Image
        with Image.open(self.root/name/'map.png') as image:
            pixels = np.asarray(image.convert('RGB')).astype(int)
        red, green, blue = pixels[..., 0], pixels[..., 1], pixels[..., 2]
        rows, columns = np.nonzero((blue - red > 50) & (green - red > 40))
        return (columns.max() - columns.min() + 1) / (rows.max() - rows.min() + 1)

    def test_web_mercator_omits_the_metre_bar_and_records_why(self):
        # At 48° N, EPSG:3857 grid distances are about 1.49 times the ground distances.
        report = self.render('web_mercator', 'EPSG:3857', formats=('png', 'svg'))
        self.assertIsNone(report['scale_bar'])
        low, high = report['scale_factor_range']
        self.assertTrue(1.45 < low <= high < 1.55, (low, high))
        self.assertIn('scale factor', report['scale_bar_note'])
        self.assertNotRegex((self.root/'web_mercator/map.svg').read_text(), r'<!-- \d[\d.]* m -->')
        self.assertEqual(json.loads((self.root/'web_mercator/report.json').read_text()), report)

    def test_conformal_projected_crss_keep_the_metre_bar(self):
        # Lambert-93 and UTM 31N, both suitable near 2° E, 48° N, stay within 1 % of true scale.
        for crs in ('EPSG:2154', 'EPSG:32631'):
            with self.subTest(crs=crs):
                name = crs.replace(':', '_')
                report = self.render(name, crs, formats=('svg',))
                low, high = report['scale_factor_range']
                self.assertTrue(.999 < low <= high < 1.001, (low, high))
                self.assertNotIn('scale_bar_note', report)
                label = f"<!-- {report['scale_bar']['length_m']:g} m -->"
                self.assertIn(label, (self.root/name/'map.svg').read_text())

    def test_geographic_map_keeps_the_projected_proportions(self):
        geographic = self.render('geographic', None)
        self.assertEqual(geographic['display_crs'], 'EPSG:4326')
        for crs in ('EPSG:2154', 'EPSG:32631'):
            with self.subTest(crs=crs):
                name = crs.replace(':', '_')
                self.render(name, crs)
                ratio = self.drawn_aspect('geographic') / self.drawn_aspect(name)
                # Equal degree spacing would make this about 1/cos(48°) = 1.49.
                self.assertAlmostEqual(ratio, 1, delta=.03)

    def test_geographic_map_centred_near_a_pole_is_refused(self):
        from shapely.geometry import box
        self.frame = self.gpd.GeoDataFrame(geometry=[box(10, 86, 20, 88)], crs='EPSG:4326')
        with self.assertRaises(ValueError):
            self.render('polar', None)
        self.assertFalse((self.root/'polar').exists())

    def test_raster_recipe_keeps_ground_proportions_in_degrees(self):
        if importlib.util.find_spec('rasterio') is None:
            self.skipTest('Raster preview needs rasterio')
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        from pyproj import Geod
        west, north, size = 2.0, 48.02, .0001
        data = np.full((200, 300), 100, dtype='float32')
        source = self.root/'terrain_degrees.tif'
        with rasterio.open(source, 'w', driver='GTiff', width=300, height=200, count=1,
                           dtype='float32', crs='EPSG:4326', nodata=-9999,
                           transform=from_origin(west, north, size, size)) as dst:
            dst.write(data, 1)
        result = run_example('map-illustration/references/python-rendering.md', '## Bounded raster preview',
                             {'raster_path': source, 'output_png': self.root/'raster.png',
                              'title': 'Synthetic terrain', 'unit_label': 'Elevation (m)'})
        box = result['ax'].get_position()
        figure_width, figure_height = result['fig'].get_size_inches()
        drawn = box.width * figure_width / (box.height * figure_height)
        geod = Geod(ellps='WGS84')
        south, east, middle = north - 200*size, west + 300*size, north - 100*size
        ground = geod.inv(west, middle, east, middle)[2] / geod.inv(west, south, west, north)[2]
        self.assertAlmostEqual(drawn / ground, 1, delta=.01)


if __name__ == '__main__':
    unittest.main()
