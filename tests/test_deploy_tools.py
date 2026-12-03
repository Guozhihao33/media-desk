import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
from werkzeug.security import check_password_hash


class SecretToolTests(unittest.TestCase):
    def test_template_merge_keeps_defaults_and_generated_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / '.env.example'
            template.write_text('# comment\nPUBLIC_ORIGIN=https://desk.example\nSECRET_KEY=\nADMIN_PASSWORD_HASH=\nCREATION_API_KEY=\n')
            output = root / '.env'
            args = ['create_secrets.py', '--template', str(template), '--output', str(output)]
            with patch.object(sys, 'argv', args), patch('getpass.getpass', return_value='fixture-password-123'), patch('builtins.print'):
                runpy.run_path(str(Path(__file__).resolve().parents[1] / 'tools/create_secrets.py'), run_name='__main__')
            values = dict(line.split('=', 1) for line in output.read_text().splitlines() if not line.startswith('#'))
            self.assertEqual(values['PUBLIC_ORIGIN'], 'https://desk.example')
            self.assertEqual(values['CREATION_API_KEY'], '')
            self.assertGreaterEqual(len(values['SECRET_KEY']), 32)
            self.assertTrue(check_password_hash(values['ADMIN_PASSWORD_HASH'].strip("'"), 'fixture-password-123'))

    def test_reuses_relay_and_tikhub_without_printing_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            config=root/'config.toml'
            config.write_text('model_provider="relay"\nmodel="fixture-model"\n[model_providers.relay]\nbase_url="https://relay.example/v1"\nwire_api="responses"\nexperimental_bearer_token="fixture-key"\n')
            key=root/'tikhub.key'
            key.write_text('fixture-tikhub')
            output=root/'.env'
            args=['create_secrets.py','--output',str(output),'--codex-config',str(config),'--tikhub-key',str(key)]
            with patch.object(sys,'argv',args),patch('getpass.getpass',return_value='fixture-password-123'),patch('builtins.print') as printer:
                runpy.run_path(str(Path(__file__).resolve().parents[1]/'tools/create_secrets.py'),run_name='__main__')
            data=dict(line.split('=',1) for line in output.read_text().splitlines())
            self.assertTrue(check_password_hash(data['ADMIN_PASSWORD_HASH'].strip("'"),'fixture-password-123'))
            self.assertEqual(data['CREATION_API_KEY'],"'fixture-key'")
            self.assertEqual(data['TIKHUB_API_KEY'],"'fixture-tikhub'")
            self.assertEqual(output.stat().st_mode&0o777,0o600)
            self.assertNotIn('fixture-key',str(printer.call_args_list))
            self.assertNotIn('fixture-tikhub',str(printer.call_args_list))

    def test_never_overwrites_existing_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'.env'
            path.write_text('keep')
            with patch.object(sys,'argv',['create_secrets.py','--output',str(path)]),self.assertRaises(SystemExit):
                runpy.run_path(str(Path(__file__).resolve().parents[1]/'tools/create_secrets.py'),run_name='__main__')
            self.assertEqual(path.read_text(),'keep')
