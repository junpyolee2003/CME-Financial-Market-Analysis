"""NQ o3103 page contract tested only with mocked HTTP, never user credentials."""
import json
import httpx
from scripts.probe_ls_nq_chart import probe_nq_chart


def test_missing_keys_make_zero_requests():
    with httpx.Client(transport=httpx.MockTransport(lambda req: (_ for _ in ()).throw(AssertionError("NETWORK")))) as c:
        r=probe_nq_chart("","",client=c)
    assert r["external_requests"]==0 and not r["execution_permitted"]


def test_one_page_bounded_oauth_and_chart_nq_not_mnq():
    seen=[]
    def respond(request):
        seen.append(request)
        if len(seen)==1:
            assert request.url.path.endswith("/oauth2/token")
            return httpx.Response(200,json={"access_token":"FAKE_TEST_TOKEN"})
        assert request.headers["tr_cd"]=="o3103"
        assert request.url.path.endswith("/overseas-futureoption/chart")
        assert json.loads(request.content)["o3103InBlock"]=={
            "shcode":"NQZ26","ncnt":1,"readcnt":30,"cts_date":"","cts_time":""}
        assert request.headers["authorization"]=="Bearer FAKE_TEST_TOKEN"
        return httpx.Response(200,json={"rsp_cd":"00000",
               "o3103OutBlock":{"shcode":"NQZ26","cts_date":"","cts_time":"","timediff":"0"},
               "o3103OutBlock1":[{"date":"20261016","time":"155900",
                  "open":"29390","high":"29391.25","low":"29389.75",
                  "close":"29391","volume":"14"}]})
    with httpx.Client(transport=httpx.MockTransport(respond)) as c:
        r=probe_nq_chart("FAKE_APP_KEY","FAKE_APP_SECRET",client=c)
    assert len(seen)==2
    assert r["status"]=="HISTORICAL_NQ_PAGE_RECEIVED"
    assert r["bar_count"]==1
    assert r["bars"][0]["close"]=="29391"
    assert r["source_scope"]=="SINGLE_CONTRACT_UNVERIFIED_HISTORICAL_CHART_NOT_PIT"
    assert r["external_requests"]==2 and r["account_requests"]==0 and not r["execution_permitted"]
    assert "FAKE_TEST_TOKEN" not in str(r) and "FAKE_APP_SECRET" not in str(r)


def test_wrong_contract_and_entitlement_fail_closed():
    def respond(req):
        if req.url.path.endswith("/oauth2/token"):
            return httpx.Response(200,json={"access_token":"TEST_TOKEN"})
        return httpx.Response(200,json={"rsp_cd":"00000",
              "o3103OutBlock":{"shcode":"MNQZ26"},
              "o3103OutBlock1":[]})
    with httpx.Client(transport=httpx.MockTransport(respond)) as c:
        r=probe_nq_chart("KEY","SECRET",client=c)
    assert r["status"]=="BLOCKED" and r["reason"]=="SANITIZED_NQ_HISTORY_FAILURE"
    assert r["account_requests"]==0 and "TEST_TOKEN" not in str(r)
