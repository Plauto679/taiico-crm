import os
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobs import run_renewal_agent as job


class VerificationPauseTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'state.json'
        env = patch.dict(os.environ, RENEWAL_AGENT_AUTOMATION_STATE_FILE=str(self.path))
        env.start()
        self.addCleanup(env.stop)
        for name in ('send_email_smtp', 'renewal_smtp_settings', 'mark_verification',
                     'verified_session', 'process_one_subprocess', 'finish_run'):
            stub = patch.object(job, name)
            setattr(self, name, stub.start())
            self.addCleanup(stub.stop)
        self.done = ({'status': 'completed', 'detail': 'ok'}, False)
        self.finish_run.return_value = dict(status='completed', selected=3, succeeded=3,
                                            failed=0, aborted=False, run_id='r')

    def test_pause_retry_current_only_and_notify_each_operator(self):
        self.process_one_subprocess.side_effect = [self.done, job.verification_result(), self.done, self.done]
        self.verified_session.side_effect = [False, False, True]
        with patch.object(job.time, 'sleep'):
            job.process_queue('r', ['a','b','c'], [], date.today())
        self.assertEqual(self.process_one_subprocess.call_args_list,
                         [call('r', task) for task in ('a','b','b','c')])
        self.assertEqual(self.mark_verification.call_args_list, [call('r', True), call('r', False)])
        self.assertEqual([c.kwargs['recipients'] for c in self.send_email_smtp.call_args_list],
                         [['pamela.alfaro@taiico.com'], ['alberto.alfaro@taiico.com']])
        self.assertEqual(len(self.finish_run.call_args.args[1]), 3)
        self.assertFalse(self.finish_run.call_args.kwargs['aborted'])

    def test_restart_while_paused_retries_only_missing_notice_and_restores_progress(self):
        self.process_one_subprocess.side_effect = [self.done, job.verification_result(), self.done, self.done]
        self.send_email_smtp.side_effect = [OSError(), None, None]
        self.verified_session.side_effect = [False, True]
        with patch.object(job.time, 'sleep', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            job.process_queue('r', ['a','b','c'], [], date.today())
        state = job.read_state(self.path)
        self.assertEqual(state['remaining'], ['b','c'])
        self.assertEqual(state['status'], 'waiting_for_operator')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with patch.object(job, 'should_run', return_value=False), patch.object(job, 'execute_batch') as new:
            self.assertEqual(job.run(), 0)
            new.assert_not_called()
        self.assertEqual(self.send_email_smtp.call_count, 3)
        self.assertEqual(self.send_email_smtp.call_args.kwargs['recipients'], ['pamela.alfaro@taiico.com'])
        self.assertEqual(len(self.finish_run.call_args.args[1]), 3)
        self.assertEqual(job.read_state(self.path)['status'], 'completed')

    def test_precheck_challenge_does_not_register_collection_failure(self):
        task = SimpleNamespace(id='a', policy_number='123', renewal_deadline=date.today(),
                               rfc='', client_name='', original_policy_number=None)
        check = SimpleNamespace(error_message='MFA_REQUIRED: verify')
        with patch.object(job, 'SessionLocal') as session, patch.object(job, 'PAUSE_ON_MFA', True), \
             patch.object(job, 'selected_tasks', return_value=[task]), \
             patch.object(job, 'check_metlife_gmm_collection', return_value=check), \
             patch.object(job, 'persist_collection_check') as save, patch.object(job, 'persist_result') as result:
            session.return_value.__enter__.return_value.get.return_value = task
            self.assertEqual(job.process_one_reconciled('r', 'a'), job.verification_result())
            save.assert_not_called()
            result.assert_not_called()
