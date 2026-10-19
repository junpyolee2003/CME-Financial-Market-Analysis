"""Check actual Cloud service loop wires inference to candidate control boundary.

This test does not start the service or contact LS.
"""
import ast
import unittest
from pathlib import Path
class RuntimeWiringTests(unittest.TestCase):
    def test_inference_loop_is_wired_and_no_sdk_dispatch(self):
        src=Path("services/trading/bplus/work15/service.py").read_text()
        ast.parse(src)
        self.assertIn("candidate_from_inference(r,expected_contract=contract)",src)
        self.assertIn("cstate=control.status()",src)
        self.assertIn("BLOCKED_PG_STOPPED_OR_EXPIRED",src)
        self.assertIn("@app.get('/v1/operations/status')",src)
        self.assertIn("automatic_broker_execution=False",src)
        self.assertIn("NO_ACCEPTED_PRODUCTION_OBSERVATIONS",src)
        self.assertIn("BROKER_EVIDENCE_PROVIDER_NOT_CONNECTED",src)
        self.assertIn("PROTECTIVE_EXIT_EXECUTOR_NOT_CONNECTED",src)
        self.assertNotIn("execute_with_attested_gate(",src)
        self.assertNotIn("submit_candidate(",src)
        self.assertIn("broker_evidence_provider='NOT_CONNECTED'",src)
        self.assertIn("protective_exit_executor='NOT_CONNECTED'",src)
if __name__=="__main__":unittest.main()
