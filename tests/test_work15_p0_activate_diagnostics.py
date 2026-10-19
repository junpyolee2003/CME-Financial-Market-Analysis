import unittest
from unittest.mock import Mock,patch
from scripts.work15_p0_activate_diagnostics import activate
class Tests(unittest.TestCase):
 def mock_run(self,args,timeout=20):
  if "--property=MainPID" in args:return Mock(stdout="1234",returncode=0)
  if "--property=ExecStart" in args:
   return Mock(stdout="/home/x/scripts/work15_research_shadow.py",returncode=0)
  if args[:2]==["sudo","-n"]:return Mock(stdout="",returncode=0)
  if "is-active" in args:return Mock(stdout="active",returncode=0)
  return Mock(stdout="",returncode=0)
 def test_dry_does_not_restart(self):
  invoked=[]
  def runner(*a,**kw):
   invoked.append(a[0]);return self.mock_run(*a,**kw)
  out=activate(False,runner)
  self.assertEqual(out["status"],"RESTART_READY_OPERATOR_CONFIRMATION_REQUIRED")
  self.assertFalse(any(cmd and cmd[0]=="sudo" for cmd in invoked))
 def test_mismatch_fail_closed(self):
  def runner(args,timeout=20):
   if "ExecStart" in "".join(args):return Mock(stdout="/usr/bin/other",returncode=0)
   return Mock(stdout="12",returncode=0)
  self.assertEqual(activate(True,runner)["status"],"BLOCKED_UNMATCHED_SERVICE_CODE")
 def test_restart_is_only_shadow_service(self):
  called=[]
  def runner(args,timeout=20):
   called.append(args)
   return self.mock_run(args,timeout)
  out=activate(True,runner)
  self.assertEqual([a for a in called if a and a[0]=="sudo"],[
   ["sudo","-n","systemctl","restart","work15-research-shadow.service"]])
  self.assertFalse(out["execution_permitted"])
if __name__=="__main__":unittest.main()
