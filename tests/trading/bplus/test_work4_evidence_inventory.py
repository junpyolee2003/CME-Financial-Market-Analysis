"""Offline evidence inventory fixtures; no external access."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from scripts.work4_evidence_inventory import inspect


def baseline(tmp_path):
    acceptance=tmp_path/"acceptance.json"
    keys=[
        "NQ_CONTRACT_ROLL_SESSION_VERIFIED","MACRO_RELEASE_RECEIPT_VINTAGES_AUDITED",
        "LS_BAR_TIMEZONE_ENDLABEL_ATTESTED","DST_SPECIAL_SESSION_ROLLOVER_VALIDATED",
        "GOLD_AUTHORIZED_READONLY_EXPORT_OR_EXPLICIT_BLOCK",
        "ACTUAL_NEWS_MNQ_REACTION_OR_EXPLICIT_BLOCK","RECOVERY_FENCING_DURABILITY_FAULTS"]
    checks={k:{"status":"BLOCKED_EXTERNAL"} for k in keys}
    checks.update({f"ALREADY_PASS_{i}":{"status":"PASS"} for i in range(18)})
    acceptance.write_text(json.dumps({"checks":checks}),encoding="utf8")
    identity=tmp_path/"identity.json"
    identity.write_text(json.dumps({"sha256":"a"*64}),encoding="utf8")
    return acceptance,identity


def test_no_data_explicit_unverified_and_preserves_original_25(tmp_path):
    a,i=baseline(tmp_path)
    original=a.read_bytes()
    r=inspect(acceptance=a,identity=i)
    assert r["fixed_acceptance"]=={"passing":18,"required":25,"unchanged":True}
    assert len(r["remaining_gate_ids"])==7
    assert r["work3_bundle"]["state"]=="NOT_PROVIDED"
    assert r["gold_metadata"]["accepted_news_rows"]==0
    assert r["wsl2_host"]["reported_ext4_24h"] is False
    assert r["actual_25_gate_promotions"]==0
    assert r["account_requests"]==r["orders"]==0
    assert a.read_bytes()==original


def test_present_work3_archive_not_claimed_matching_other_hash(tmp_path):
    a,i=baseline(tmp_path)
    path=tmp_path/"work3.zip"
    with ZipFile(path,"w") as z:z.writestr("MANIFEST.json","{}")
    r=inspect(acceptance=a,identity=i,bundle=path)
    assert r["work3_bundle"]["state"]=="PRESENT_HASH_CHECKED"
    assert r["work3_bundle"]["sha256_matches_work3"] is False


def test_traversal_bundle_is_refused(tmp_path):
    a,i=baseline(tmp_path)
    path=tmp_path/"bad.zip"
    with ZipFile(path,"w") as z:z.writestr("../escape","private")
    with pytest.raises(ValueError,match="ZIP_PATH_TRAVERSAL"):
        inspect(acceptance=a,identity=i,bundle=path)


def test_claimed_24h_without_real_elapsed_remains_unverified(tmp_path):
    a,i=baseline(tmp_path)
    host=tmp_path/"host.json"
    host.write_text(json.dumps({"inventory":{"wsl_ext4_target_available":True},
        "long_soak_24h_pass":True,
        "actual_elapsed_seconds":119,
        "status":"OFFLINE_QA_COMPLETED_NOT_G_INT3_APPROVAL",
        "soak":{"long_soak_24h_pass":True},
        "w2_crash_passed":58,"w2_error_passed":15,"w3_passed":9}))
    r=inspect(acceptance=a,identity=i,host_receipt=host)
    assert r["wsl2_host"]["reported_ext4_24h"] is False
    assert not r["wsl2_host"]["independently_host_reboot_verified"]


def test_synthetic_gold_record_does_not_prove_original_first_receipt(tmp_path):
    a,i=baseline(tmp_path)
    news=tmp_path/"gold.jsonl"
    record={
        "exportVersion":"gold.NewsItem.v1",
        "sourceId":"WalterBloomberg","externalId":"301",
        "id":"WalterBloomberg-301",
        "sourceUrl":"https://t.me/WalterBloomberg/301",
        "bodyHash":hashlib.sha256(b"synthetic").hexdigest(),
        "headline":"Synthetic macro release","publishedAt":"2026-10-17T09:00:00Z",
        "receivedAt":"2026-10-17T09:00:02Z",
        "classifiedAt":"2026-10-17T09:00:03Z",
        "assets":["NASDAQ"],"categories":["INFLATION"],
        "direction":[{"asset":"NASDAQ","direction":"uncertain","confidence":"medium","basis":"price"}],
        "eventType":"INFLATION","duplicateGroupId":"synthetic",
        "originMode":"UNKNOWN","revisionHistory":"UNKNOWN_REVISION_HISTORY"
    }
    news.write_text(json.dumps(record)+"\\n")
    r=inspect(acceptance=a,identity=i,gold_export=news)
    assert r["gold_metadata"]["accepted_news_rows"]==1
    assert not r["gold_metadata"]["original_news_first_receipt_attested"]
    assert r["actual_25_gate_promotions"]==0


def test_reject_unexpected_25_gate_baseline(tmp_path):
    a,i=baseline(tmp_path)
    data=json.loads(a.read_text())
    data["checks"]["ALREADY_PASS_0"]["status"]="BLOCKED"
    a.write_text(json.dumps(data))
    with pytest.raises(ValueError,match="WORK3_18_OF_25_BASELINE_REQUIRED"):
        inspect(acceptance=a,identity=i)
