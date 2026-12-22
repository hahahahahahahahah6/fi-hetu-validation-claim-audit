import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from fi_hetu_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        subjects = ('Finnish HETU', 'Finland HETU', 'FI HETU', 'fi.hetu',
                    'Henkilotunnus', 'Finnish personal identity code',
                    'Finland personal identity code', 'Finnish personal identity number',
                    'Finland personal identity number')
        for subject in subjects:
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate HETU', 'We check personal identity code'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate Finnish HETU\n```\n~~~\ncheck FI HETU\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.fi.hetu\nstdnum.fi.hetu.validate(x)',
                       'import stdnum.fi.hetu as c\nc.is_valid(x)',
                       'from stdnum.fi import hetu as c\nc.validate(x)',
                       'from stdnum.fi.hetu import validate as v\nv(x)',
                       'validate_fi_hetu(x)', 'is_valid_finnish_hetu(x)',
                       'check_finland_hetu(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('validate_hetu(x)',
                       'from stdnum.fi.hetu import validate\nvalidate = other\nvalidate(x)',
                       'from stdnum.fi import hetu as c\nc = other\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fi.alv', 'stdnum.fi.associationid', 'stdnum.fi.veronumero', 'stdnum.fi.ytunnus'):
            for source in (f'import {module}\n{module}.validate(x)',
                           f'import {module} as c\nc.is_valid(x)',
                           f'from {module} import validate as validate_fi_hetu\nvalidate_fi_hetu(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Finnish HETU.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.fi.hetu import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'fi_hetu_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-fi-hetu-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Finnish HETU.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.fi.hetu import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-fi-hetu-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Finnish HETU.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'fi_hetu_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'fi_hetu_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.fi
        from stdnum.fi import hetu
        self.assertEqual({m.name for m in pkgutil.iter_modules(stdnum.fi.__path__)}, {'alv', 'associationid', 'hetu', 'veronumero', 'ytunnus'})
        for name in ('compact', 'validate', 'is_valid', 'format'):
            self.assertTrue(callable(getattr(hetu, name)))
        self.assertIs(hetu.format, hetu.compact)
        for name in ('checksum', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type', 'get_birth_date', 'isdigits'):
            self.assertFalse(hasattr(hetu, name))

    def test_values(self):
        from stdnum.fi import hetu
        for sign in '+-YXWVUABCDEF':
            value = '131052' + sign + '308T'
            self.assertEqual(hetu.validate(value), value)
            self.assertTrue(hetu.is_valid(value))
        for value, expected in (('131052-308T', '131052-308T'), ('131052a308t', '131052A308T'), ('  131052-308T  ', '131052-308T'), ('290200A002C', '290200A002C'), ('131052-002X', '131052-002X'), ('131052-899V', '131052-899V'), ('１３１０５２-３０８T', '131052-308T')):
            with self.subTest(value=value):
                self.assertEqual(hetu.validate(value), expected)
                self.assertTrue(hetu.is_valid(value))
        self.assertEqual(hetu.compact('  131052 308t  '), '131052 308T')
        self.assertEqual(hetu.compact('131052-308Ｔ'), '131052-308Ｔ')
        for value in ('131052-900W', '131052-9085', '131052-9993'):
            self.assertEqual(hetu.validate(value, allow_temporary=True), value)
            self.assertTrue(hetu.is_valid(value, allow_temporary=True))

    def test_errors(self):
        from stdnum.fi import hetu
        from stdnum.exceptions import InvalidFormat, InvalidComponent, InvalidChecksum
        cases = ((InvalidFormat, ('', '131052-308', '131052308T', '131052-308TT', '131052 308T', '131052G308T', '131052-308G', '131052-308I', '131052-308O', '131052-308Z', '131052-308Ｔ')),
                 (InvalidComponent, ('310252-308Y', '131352-308T', '001052-308T', '290200-002C', '290201A002S', '131052-000T', '131052-001T', '131052-900W', '131052-9085', '131052-9993')),
                 (InvalidChecksum, ('131052-308U',)))
        for error, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        hetu.validate(value)
                    self.assertFalse(hetu.is_valid(value))
