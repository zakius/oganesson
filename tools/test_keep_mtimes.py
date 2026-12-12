"""Regression checks for onboarding across a source reset, without a Chromium checkout."""
import tempfile
import unittest
from pathlib import Path

from keep_mtimes import ONBOARDING, STRINGS, restore, save


class OnboardingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name)
        self.manifest = str(self.src / 'times')
        self.strings = self.src / STRINGS
        self.strings.parent.mkdir(parents=True)
        self.strings.write_text('generated')
        self.page = self.src / ONBOARDING / 'index.html'
        self.page.write_text('page')
        self.generated = self.src / 'out/Release/gen' / ONBOARDING / 'dist/old.js'
        self.generated.parent.mkdir(parents=True)
        self.generated.touch()
        save(self.src, self.manifest)
        self.strings.unlink()

    def test_unchanged(self):
        self.page.touch()
        restore(self.src, self.manifest)
        self.assertEqual(self.strings.read_text(), 'generated')
        self.assertTrue(self.generated.exists())

    def test_new_asset(self):
        self.page.with_name('asset.svg').touch()
        restore(self.src, self.manifest)
        self.assertFalse(self.strings.exists())
        self.assertFalse(self.generated.exists())

    def test_changed_page(self):
        self.page.write_text('updated')
        restore(self.src, self.manifest)
        self.assertFalse(self.generated.exists())

    def test_missing_fingerprint_invalidates_outputs(self):
        Path(self.manifest + '.onboarding').unlink()
        restore(self.src, self.manifest)
        self.assertFalse(self.generated.exists())
