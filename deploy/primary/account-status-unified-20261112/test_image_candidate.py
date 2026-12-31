import hashlib
import json
import pathlib
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch
import image_candidate as c
import readiness

class CandidateChecks(unittest.TestCase):
    def test_only_release_operations_can_differ(self):
        path='deploy/primary/account-status-unified-20261112/operations.py'
        c.scope(c.TARGET,c.TARGET,c.REVIEW,[path])
        for sha,changes,operator in [
            (c.CURRENT,c.REVIEW,[path]),(c.TARGET,c.REVIEW|{'backend/other.go'},[path]),
            (c.TARGET,c.REVIEW,[]),(c.TARGET,c.REVIEW,[path,'.github/workflows/deploy-adobe-relay.yml']),
            (c.TARGET,c.REVIEW,[path,'backend/internal/service/account_test_service.go'])
        ]:
            with self.assertRaises(ValueError):
                c.scope(c.TARGET,sha,changes,operator)
    def test_candidate_file_digests(self):
        d=pathlib.Path(__file__).parent
        hashes=json.loads((d/'image_candidate.json').read_text())
        self.assertEqual(set(hashes),c.REVIEW)
        for filename,digest in hashes.items():
            self.assertEqual(hashlib.sha256((d.parents[2]/filename).read_bytes()).hexdigest(),digest)
    def test_busy_or_unknown_window_stops(self):
        quiet=dict(complete=True,waiting=0,account_slots=2,inputs=0,checks=0,load1=0.1,
                   ram_available_mib=20000,health=200,http5xx_5m=0,ok_5m=100,oom=False)
        readiness.require_headroom(quiet)
        for name,value in dict(complete=False,waiting=1,account_slots=13,inputs=17,checks=3,
                               load1=7,ram_available_mib=100,health=503,http5xx_5m=3,oom=True).items():
            with self.assertRaises(RuntimeError):
                readiness.require_headroom(dict(quiet,**{name:value}))
        with self.assertRaises(KeyError):
            readiness.require_headroom(dict(complete=True))
    def test_wrong_build_cannot_dispatch(self):
        for phase,sha,build in [('start',c.CURRENT,c.RUN), ('prepare',c.TARGET,'0'),('archive',c.TARGET,c.RUN)]:
            with patch.object(sys,'argv',['ops',phase,sha,build]), patch.object(subprocess,'run') as call:
                with self.assertRaises(AssertionError):
                    runpy.run_path(str(pathlib.Path(__file__).with_name('operations.py')))
                call.assert_not_called()
    def test_no_historical_receipts_transferred(self):
        for phase in ('preflight','start','status','verify'):
            with patch.object(sys,'argv',['ops',phase,c.TARGET,c.RUN]), patch.object(subprocess,'run') as call:
                namespace=runpy.run_path(str(pathlib.Path(__file__).with_name('operations.py')))
                self.assertEqual({s for s in namespace['staged'] if s.endswith('.json')},{'image_candidate.json','migration-manifest.json'})
                self.assertTrue(call.called)
                for req in call.call_args_list:
                    self.assertEqual(req.args[0][0],'ssh')
                    compile(req.kwargs['input'],'<remote>','exec')

    def test_live_release_identity(self):
        folder=pathlib.Path(__file__).parent
        self.assertIn("sha256:16b74e4c4e40ef94cf18a85af56c7964df33503d4146dbaf0e63deb81fbe4b23",(folder/'readiness.py').read_text())
        self.assertEqual(c.CURRENT, '3b32af5482f4cf12a9fb92392be36384bfbb4e14')
        for name in ('audit.py','driver.py','rolling.py','load-candidate.py'):
            self.assertIn("adobe-relay:"+c.CURRENT, (folder/name).read_text())
