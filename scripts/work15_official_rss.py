"""Official-source RSS news receipts for isolated Work15 research.

Public Fed/BLS releases only; these do NOT reproduce the trained FinancialJuice/
Webull news universe, nor establish continuous collector uptime. A story first
observed now is NEVER backdated to its publication timestamp for PIT features.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from xml.etree import ElementTree as ET

FEEDS={
    "FED_PRESS":"https://www.federalreserve.gov/feeds/press_all.xml",
    "FED_MONETARY":"https://www.federalreserve.gov/feeds/press_monetary.xml",
    "BLS_CPI":"https://www.bls.gov/feed/cpi.rss",
}
MAX_BYTES=2_000_000
MAX_ITEMS=100

def parse_feed(payload, channel, received_at, limit=MAX_ITEMS):
    if len(payload)>MAX_BYTES:raise ValueError("OVERSIZED_RSS")
    root=ET.fromstring(payload)
    entries=root.findall("./channel/item")
    if not entries:
        entries=root.findall("{http://www.w3.org/2005/Atom}entry")
    if not entries:raise ValueError("NO_RSS_ITEMS")
    out=[];seen=set();skipped=0
    for entry in entries[:limit]:
        def field(*names):
            for name in names:
                node=entry.find(name)
                if node is not None and node.text and node.text.strip():
                    return node.text.strip()
            return ""
        title=field("title","{http://www.w3.org/2005/Atom}title")
        published=field("pubDate","{http://www.w3.org/2005/Atom}published","{http://www.w3.org/2005/Atom}updated")
        ident=field("guid","{http://www.w3.org/2005/Atom}id","link")
        if not ident:
            link=entry.find("{http://www.w3.org/2005/Atom}link")
            if link is not None:ident=link.attrib.get("href","")
        if not title or not published or not ident:
            skipped+=1;continue
        try:
            dt=parsedate_to_datetime(published)
            if dt is None:
                dt=datetime.fromisoformat(published.replace("Z","+00:00"))
            if dt.tzinfo is None:raise ValueError("NAIVE_PUBLICATION_TIME")
            dt=dt.astimezone(timezone.utc)
        except (ValueError,TypeError,OverflowError):
            skipped+=1;continue
        if dt>received_at:
            skipped+=1;continue
        digest=hashlib.sha256((channel+"|"+ident).encode("utf-8")).hexdigest()
        if digest in seen:continue
        seen.add(digest)
        out.append({"kind":"news","channel":channel,"message_id":digest,
                    "revision":0,"published_at":dt.isoformat(),
                    "received_at":received_at.isoformat(),
                    "available_at":received_at.isoformat(),
                    "text":title[:1600],"source":"OFFICIAL_RSS_FIRST_SEEN",
                    "source_receipt_verified":True,
                    "historical_publication_receipt_verified":False})
    if not out:raise ValueError("NO_VALID_DATED_RSS_ITEMS")
    return out,skipped

def get_feed(url, *,max_bytes=MAX_BYTES):
    expected=urlparse(url).hostname
    if expected not in ("www.federalreserve.gov","www.bls.gov"):
        raise ValueError("UNAPPROVED_RSS_HOST")
    request=Request(url,headers={"User-Agent":"Work15-Research-RSS/1.0"})
    with urlopen(request,timeout=18) as response:
        if urlparse(response.geturl()).hostname!=expected:
            raise ValueError("REDIRECTED_OFF_APPROVED_HOST")
        payload=response.read(max_bytes+1)
    if len(payload)>max_bytes:raise ValueError("OVERSIZED_RSS")
    return payload

def collect(feeds=None,fetch=get_feed,clock=None):
    feeds=FEEDS if feeds is None else feeds
    clock=(lambda:datetime.now(timezone.utc)) if clock is None else clock
    records={};statuses=[]
    for channel,url in feeds.items():
        try:
            xml=fetch(url)
            received=clock()
            if received.tzinfo is None:raise ValueError("NAIVE_RECEIPT")
            received=received.astimezone(timezone.utc)
            rows,skipped=parse_feed(xml,channel,received)
            for row in rows:
                key=(row["channel"],row["message_id"])
                if key in records and records[key]!=row:raise ValueError("CONFLICTING_FEED_IDS")
                records[key]=row
            statuses.append({"channel":channel,"status":"RECEIVED",
                             "records":len(rows),"invalid_or_undated":skipped})
        except Exception as exc:
            # Never echo exception text, request URLs, or any credentials.
            status={"channel":channel,"status":"FAILED","reason_class":type(exc).__name__}
            if isinstance(exc,HTTPError):status["http_status"]=int(exc.code)
            statuses.append(status)
    news=sorted(records.values(),key=lambda x:(x["available_at"],x["channel"],x["message_id"]))
    return news,statuses

def write_jsonl(path,rows):
    p=Path(path)
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x",encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row,ensure_ascii=False,sort_keys=True)+"\n")
    p.chmod(0o600)
