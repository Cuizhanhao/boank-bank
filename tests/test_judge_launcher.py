import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from judge_launcher import DEFAULTS, CONFIG_KEYS, SetupError, read_config, validate_config, save_config, isolated_env, test_model as check_model_connection, ensure_judge_data, choose_port, start_service, stop_service, LauncherLock


class JudgeLauncherTests(unittest.TestCase):
    def test_modes_and_sensitive_config_validation(self):
        cloud={**DEFAULTS,'BANK_MODEL_KEY':'fake-test-only'}
        self.assertEqual(validate_config(cloud)['BANK_MODEL_PROVIDER'],'cloud')
        for values in ({'BANK_MODEL_KEY':''},{'BANK_MODEL_KEY':'fake\nBANK_MODEL_PROVIDER=rules'},{'BANK_MODEL_URL':'http://example.invalid/chat/completions'},{'BANK_MODEL_URL':'https://example.invalid/?key=fake'},{'BANK_MODEL_NAME':''}):
            with self.assertRaises(SetupError):validate_config({**cloud,**values})
        local=validate_config({**cloud,'BANK_MODEL_PROVIDER':'ollama','BANK_MODEL_URL':'http://127.0.0.1:11434/api/chat'})
        self.assertEqual(local['BANK_MODEL_KEY'],'')
        self.assertTrue(all(not validate_config({**cloud,'BANK_MODEL_PROVIDER':'rules'})[key] for key in CONFIG_KEYS[1:]))

    def test_config_roundtrip_and_atomic_failure_preserve_existing(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);original={**DEFAULTS,'BANK_MODEL_KEY':'fake-test-only'}
            save_config(root,original);self.assertEqual(read_config(root),original)
            before=(root/'.env').read_bytes()
            with patch('judge_launcher.os.replace',side_effect=OSError('denied')):
                with self.assertRaises(SetupError):save_config(root,{**original,'BANK_MODEL_KEY':'changed-fake'})
            self.assertEqual((root/'.env').read_bytes(),before)
            self.assertEqual(list(root.glob('.env-*.tmp')),[])

    def test_invalid_config_is_not_silently_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);self.assertEqual(read_config(root)['BANK_MODEL_KEY'],'')
            (root/'.env').write_text('UNEXPECTED=fake',encoding='utf-8')
            with self.assertRaises(SetupError):read_config(root)
            self.assertEqual((root/'.env').read_text(),'UNEXPECTED=fake')

    def test_model_test_uses_stdin_and_does_not_echo_worker_details(self):
        config={**DEFAULTS,'BANK_MODEL_KEY':'fake-test-only'}
        with patch('judge_launcher.subprocess.run') as run:
            run.return_value=MagicMock(returncode=0,stdout=json.dumps({'ok':True}))
            self.assertIn('通过',check_model_connection(config))
            self.assertNotIn('fake-test-only',str(run.call_args.args[0]))
            self.assertIn('fake-test-only',run.call_args.kwargs['input'])
            run.return_value=MagicMock(returncode=1,stdout=json.dumps({'ok':False,'reason':'bad fake-test-only'}))
            with self.assertRaises(SetupError) as error:check_model_connection(config)
            self.assertNotIn('fake-test-only',str(error.exception))
        with patch('judge_launcher.subprocess.run',side_effect=subprocess.TimeoutExpired('worker',65)):
            with self.assertRaisesRegex(SetupError,'超时'):check_model_connection(config)

    def test_rules_mode_never_calls_model_and_env_is_not_inherited(self):
        with patch('judge_launcher.subprocess.run') as run:
            check_model_connection({**DEFAULTS,'BANK_MODEL_PROVIDER':'rules'});run.assert_not_called()
        with patch.dict('os.environ',{'BANK_MODEL_KEY':'fake-secret','BANK_MODEL_PROVIDER':'cloud'}):
            env=isolated_env();self.assertNotIn('BANK_MODEL_KEY',env);self.assertNotIn('BANK_MODEL_PROVIDER',env)

    def test_new_data_and_reuse_never_reset_existing_records(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path,note=ensure_judge_data(root);before=path.read_bytes()
            self.assertEqual(path.name,'judge-review.sqlite3');self.assertIn('初始化',note)
            path2,note2=ensure_judge_data(root)
            self.assertEqual(path,path2);self.assertIn('复用',note2);self.assertEqual(path.read_bytes(),before)
            path.write_bytes(b'not a database')
            with self.assertRaises(SetupError):ensure_judge_data(root)
            self.assertEqual(path.read_bytes(),b'not a database')

    def test_port_selection_does_not_stop_existing_listener(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.listen()
            self.assertNotEqual(choose_port(port),port)
            self.assertEqual(sock.getsockname()[1],port)

    def test_only_owned_process_is_stopped(self):
        process=MagicMock();process.poll.return_value=None
        stop_service(process);process.terminate.assert_called_once();process.wait.assert_called_once()
        done=MagicMock();done.poll.return_value=0;stop_service(done);done.terminate.assert_not_called()
        stop_service(None)

    def test_start_passes_no_key_in_command_and_checks_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);config=validate_config({**DEFAULTS,'BANK_MODEL_PROVIDER':'rules'})
            process=MagicMock();process.poll.return_value=None
            response=MagicMock();response.__enter__.return_value=response
            response.read.return_value=json.dumps({'ok':True,'mode':'local-simulation','planner':{'provider':'rules'}}).encode()
            with patch('judge_launcher.ensure_judge_data',return_value=(root/'data'/'judge-review.sqlite3','fixture')),patch('judge_launcher.subprocess.Popen',return_value=process) as popen,patch('judge_launcher.urllib.request.urlopen',return_value=response):
                actual,address,note=start_service(root,config,port=12345)
            self.assertIs(actual,process);self.assertEqual(address,'http://127.0.0.1:12345/')
            self.assertNotIn('BANK_MODEL_KEY',popen.call_args.kwargs['env'])
            self.assertIn('--database',popen.call_args.args[0])

    def test_launcher_lock_releases_without_removing_user_data(self):
        with tempfile.TemporaryDirectory() as directory:
            first=LauncherLock(directory).acquire()
            try:
                with self.assertRaises(SetupError):LauncherLock(directory).acquire()
            finally:first.close()
            second=LauncherLock(directory).acquire();second.close()

    def test_unwritable_launcher_directory_has_actionable_error(self):
        with patch.object(Path,'open',side_effect=PermissionError()):
            with self.assertRaisesRegex(SetupError,'不可写'):LauncherLock(Path.cwd()).acquire()

    @unittest.skipUnless(os.name=='nt','Windows GUI construction check')
    def test_gui_builds_masked_key_and_requires_explicit_network_action(self):
        import tkinter as tk
        from judge_launcher import JudgeLauncher
        with tempfile.TemporaryDirectory() as directory:
            window=tk.Tk();window.withdraw()
            try:
                with patch('judge_launcher.test_model') as network,patch('judge_launcher.start_service') as start:
                    app=JudgeLauncher(window,directory);window.update_idletasks()
                    self.assertEqual(app.key.get(),'');self.assertEqual(app.entries[2].cget('show'),'●')
                    self.assertFalse((Path(directory)/'.env').exists());network.assert_not_called();start.assert_not_called()
            finally:window.destroy()
