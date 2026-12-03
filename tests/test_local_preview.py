"""Local preview reads configuration as data, without evaluating shell syntax."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tools.run_local import load_env


class LocalPreviewTests(unittest.TestCase):
    def test_quotes_and_dollar_signs_are_literal_and_env_wins(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'PORT': '9000'}, clear=True):
            path = Path(tmp) / '.env'
            path.write_text('# settings\nPORT=8766\nSECRET_KEY=\'literal-$value\'\nAI302_API_KEY="literal $(not-a-command)"\n')
            load_env(path)
            self.assertEqual(os.environ['PORT'], '9000')
            self.assertEqual(os.environ['SECRET_KEY'], 'literal-$value')
            self.assertEqual(os.environ['AI302_API_KEY'], 'literal $(not-a-command)')

    def test_malformed_and_missing_env_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '.env'
            with self.assertRaises(ValueError):
                load_env(path)
            path.write_text('export PORT=1234\n')
            with self.assertRaises(ValueError):
                load_env(path)
