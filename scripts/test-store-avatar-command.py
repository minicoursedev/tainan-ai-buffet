import io
import json
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from PIL import Image

sync = runpy.run_path(str(Path(__file__).with_name('store-avatar-sync.py')))
PROFILE = 'https://www.threads.com/@somewhere'
AVATAR = 'https://instagram.example.fbcdn.net/files/new-format-portrait.jpg'


def profile_page(username='somewhere', *, metadata=''):
    record = json.dumps({'username': username, 'profile_pic_url_hd': AVATAR})
    return (f'{metadata}<script type="application/json">{record}</script>').encode()


class OfficialAvatar(unittest.TestCase):
    def test_supported_raster_decoders_produce_publishable_webp(self):
        for fmt in ('AVIF', 'TIFF', 'PNG'):
            with self.subTest(fmt=fmt):
                source = io.BytesIO()
                Image.new('RGB', (301, 310), 'blue').save(source, fmt)
                data, _ = sync['render'](sync['decode'](source.getvalue()))
                with Image.open(io.BytesIO(data)) as actual:
                    self.assertEqual((actual.format, actual.size), ('WEBP', (256, 256)))
        with self.assertRaises(ValueError):
            sync['decode'](b'<html>an error</html>')

    def test_account_field_is_enough_even_without_open_graph_image(self):
        photo = {'platform': 'threads', 'source': PROFILE}
        candidates = sync['discover_candidates'](photo, profile_page(), PROFILE)
        self.assertEqual([url for url, evidence in candidates], [AVATAR])
        self.assertIn('profile_pic_url_hd', candidates[0][1])
        for final, body in ((PROFILE, profile_page('other')), ('https://elsewhere.example/@somewhere', profile_page()),
                            (PROFILE, profile_page(metadata='<meta property="og:url" content="https://www.threads.com/@other">'))):
            with self.subTest(final=final, body=body), self.assertRaises(ValueError):
                sync['discover_candidates'](photo, body, final)

    def test_store_without_prior_photo_can_verify_its_known_profile(self):
        client = Mock()
        photo = io.BytesIO()
        Image.new('RGB', (300, 300), 'red').save(photo, 'JPEG')
        client.get.side_effect = [(200, profile_page(), {}, PROFILE), (200, photo.getvalue(), {}, AVATAR)]
        store = {'id': 'somewhere', 'name': '某店', 'social': {'threads': PROFILE}}
        with tempfile.TemporaryDirectory() as directory:
            assets = Path(directory)
            record, patch, status, _ = sync['sync_one'](store, {}, client, assets, verify_source=True)
            self.assertEqual(status, 'updated')
            self.assertEqual(patch['after']['source'], PROFILE)
            self.assertEqual(patch['after']['status'], 'verified')
            self.assertEqual(record['imageUrl'], AVATAR)
            self.assertTrue((assets / patch['filename']).is_file())
            client.reset_mock()
            self.assertIsNone(sync['sync_one'](store, {}, client, assets)[1])
            client.get.assert_not_called()


if __name__ == '__main__':
    unittest.main()
