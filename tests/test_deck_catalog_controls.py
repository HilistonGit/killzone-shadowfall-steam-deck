import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_ab_controls import CATALOGS, check_catalog


class CatalogStartup(unittest.TestCase):
    def test_require_exact_arm_and_single_complete_import(self):
        for arm, (digest, size) in enumerate(CATALOGS):
            env = {'KZSF_SHADER_CATALOG_DIR': '/bench/shader-catalogs/' + digest}
            pre = f'Shader catalog: preparing {size} supplied recipes before play\n'
            post = f'Shader catalog: accepted {size} pipeline recipes, imported 589 blobs; coverage=partial\n'
            check_catalog(env, pre + post, bool(arm))
            for invalid in (pre, post, pre + post * 2, pre + post.replace(str(size), '8840')):
                with self.assertRaises(ValueError):
                    check_catalog(env, invalid, bool(arm))
            with self.assertRaises(ValueError):
                check_catalog(env, pre + post, not arm)
            with self.assertRaises(ValueError):
                check_catalog({}, pre + post, bool(arm))

    def test_embedded_import_requires_build_and_independent_flight(self):
        from deck_ab_controls import check_embedded
        m = dict(build_sha256='e'*64, flight_verified=True, overrides={})
        log = ('Shader catalog: preparing 8670 supplied recipes before play\n'
               'Shader catalog: accepted 8670 pipeline recipes, imported 20 blobs; coverage=partial\n')
        check_embedded(m, log, 'e'*64, 8670)
        for mismatch in (dict(build_sha256='a'*64), dict(flight_verified=False),
                         dict(overrides={'KZSF_SHADER_CATALOG_DIR':'test'}),
                         dict(overrides={'GOW3_SHADER_CATALOG_DIR':'test'})):
            with self.assertRaises(ValueError):
                check_embedded(m | mismatch, log, 'e'*64, 8670)
        with self.assertRaises(ValueError):
            check_embedded(m, log+'Shader catalog: NOT prepared', 'e'*64, 8670)
