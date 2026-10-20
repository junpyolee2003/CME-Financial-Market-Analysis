"""Standalone Silver-style Telegram User API -> Work15 SHADOW news receiver.

Separate local Telethon session; never uses bot token, issues orders, or changes
running systemd services. Requires operator-owned 0600 env file. No historical
backfill: only newly received messages. Durable SQLite outbox retries failures.
"""
import argparse,asyncio,json,os,re,sqlite3,stat,urllib.request
from datetime import datetime,timezone
from pathlib import Path

CHANNELS=('financialjuice','marketfeed','WalterBloomberg','TheKobeissiLetter','investinglivenews')
ROOT=Path.home()/'.config/work15'

def settings(path):
    p=Path(path).expanduser().resolve()
    if p.stat().st_mode & 0o077:raise ValueError('CONFIG_MUST_BE_PRIVATE_0600')
    data={}
    for line in p.read_text().splitlines():
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line:continue
        k,v=line.split('=',1)
        data[k.strip()]=v.strip().strip('"').strip("'")
    return data

def store(db,row):
    with db:
        db.execute('INSERT OR IGNORE INTO queue(channel,msg_id,payload,sent) VALUES(?,?,?,0)',
          (row['channel'],row['message_id'],json.dumps(row,ensure_ascii=False)))

def deliver(dbpath,token):
    # Independent connection: Telegram event callbacks keep their own loop-thread connection.
    db=sqlite3.connect(dbpath,timeout=10)
    pending=db.execute('SELECT channel,msg_id,payload FROM queue WHERE sent=0 ORDER BY rowid LIMIT 100').fetchall()
    for channel,msgid,payload in pending:
        row=json.loads(payload)
        fields=('kind','channel','message_id','revision','published_at','received_at','available_at','text')
        clean={k:row[k] for k in fields}
        data=json.dumps({'observations':[clean],'execution_permitted':False}).encode()
        req=urllib.request.Request('http://127.0.0.1:8765/v1/observations',
             data=data,method='POST',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=12) as result:reply=json.load(result)
        if reply.get('status')!='OBSERVATIONS_STORED' or len(reply.get('accepted',[]))!=1:
            raise RuntimeError('WORK15_NEWS_NOT_ACCEPTED')
        with db:db.execute('UPDATE queue SET sent=1 WHERE channel=? AND msg_id=?',(channel,msgid))
    db.close()
    return len(pending)

async def main(args):
    from telethon import TelegramClient,events,utils
    from telethon.sessions import StringSession
    env=settings(args.config)
    api_id=int(env['API_ID']);api_hash=env['API_HASH']
    session_path=Path(args.session).expanduser().resolve()
    if args.login:
        if session_path.exists():raise FileExistsError('SESSION_ALREADY_EXISTS')
        # Interactive Telegram login; never display or log saved session.
        async with TelegramClient(StringSession(),api_id,api_hash) as client:
            session=client.session.save()
        session_path.parent.mkdir(parents=True,exist_ok=True)
        fd=os.open(session_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as handle:handle.write(session)
        print('TELEGRAM_SESSION_SAVED_PRIVATE')
        return
    if session_path.stat().st_mode & 0o077:raise ValueError('SESSION_MUST_BE_PRIVATE_0600')
    # Reuse existing Work15 local service credential without duplicating it.
    token=env.get('WORK15_SERVICE_TOKEN') or settings(ROOT/'service.env').get('WORK15_SERVICE_TOKEN','')
    if len(token)<16:raise ValueError('WORK15_SERVICE_TOKEN_REQUIRED')
    dbpath=Path(args.db).expanduser().resolve();dbpath.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(dbpath)
    db.execute('CREATE TABLE IF NOT EXISTS queue(channel TEXT,msg_id TEXT,payload TEXT,sent INTEGER,PRIMARY KEY(channel,msg_id))')
    db.commit()
    session=session_path.read_text().strip()
    client=TelegramClient(StringSession(session),api_id,api_hash,auto_reconnect=True)
    await client.connect()
    if not await client.is_user_authorized():raise RuntimeError('TELEGRAM_SESSION_UNAUTHORIZED')
    # Enumerate *all* dialogs, rather than relying on the API's default page.
    # Do not auto-join channels: membership remains an operator action.
    dialogs={}
    dialog_total=0
    async for d in client.iter_dialogs(limit=None):
        dialog_total+=1
        username=getattr(d.entity,'username',None)
        if username:dialogs[str(username).lower()]=d.entity
    if args.list_groups:
        from telethon.tl.types import User
        groups=[]
        async for d in client.iter_dialogs(limit=None):
            if d.is_group:
                groups.append({'title':d.name,'peer_id':str(utils.get_peer_id(d.entity))})
        print(json.dumps({'status':'GROUPS_LISTED','groups':groups},ensure_ascii=False))
        await client.disconnect();db.close();return
    available={name:dialogs[name.lower()] for name in CHANNELS if name.lower() in dialogs}
    group=None
    if args.group_id:
        async for d in client.iter_dialogs(limit=None):
            if d.name=='모의투자대회' and str(utils.get_peer_id(d.entity))==args.group_id:
                group=d.entity
                break
        if group is None:raise RuntimeError('TARGET_GROUP_NOT_ACCESSIBLE_WITH_THIS_TELEGRAM_ACCOUNT')
    if args.probe_group:
        if group is None:raise RuntimeError('GROUP_ID_REQUIRED_FOR_PROBE')
        samples=[]
        async for msg in client.iter_messages(group,limit=12):
            sender=await msg.get_sender()
            urls=[e.url for e in (msg.entities or []) if getattr(e,'url',None)]
            samples.append({'sender_id':getattr(sender,'id',None),
                'sender_username':getattr(sender,'username',None),
                'has_source_link':any(re.fullmatch(r'https://t\\.me/[A-Za-z0-9_]+/[1-9][0-9]*',u) for u in urls),
                'has_text':bool(msg.raw_text),
                'is_recent':(datetime.now(timezone.utc)-msg.date).total_seconds()<3600})
        print(json.dumps({'status':'GROUP_READ_ONLY_PROBE','samples':samples,'no_messages_saved':True},ensure_ascii=False))
        await client.disconnect();db.close();return
    print(json.dumps({'status':'TELEGRAM_READ_ONLY_CONNECTED','joined_channels':list(available),'dialog_count':dialog_total,
         'unavailable_channels':[x for x in CHANNELS if x not in available],
         'work15_mode':'SHADOW_NEWS_ONLY','orders_enabled':False}))
    if not available and group is None:raise RuntimeError('NO_NEWS_CHANNEL_OR_TARGET_GROUP_ACCESS')
    if group is not None:
        available={}
        print(json.dumps({'status':'GROUP_NEWS_MODE','group_access_verified':True,'orders_enabled':False}))
    by_id={utils.get_peer_id(e):name for name,e in available.items()}
    @client.on(events.NewMessage(chats=[group] if group is not None else list(available.values())))
    async def receive(event):
        name=by_id.get(event.chat_id)
        body=(event.raw_text or '').strip()
        if group is not None:
            # Only bot-produced original-source-linked alerts, not commands/status/tests.
            sender=await event.get_sender()
            # Telegram export identifies this bot by its stable sender user ID.
            # Display name and login username may differ; accept either anchored identity.
            if getattr(sender,'id',None)!=8752388304 and (getattr(sender,'username',None) or '').lower()!='cme_silver_alert_bot':
                return
            if '(테스트)' in body or '채널 상태' in body:return
            print(json.dumps({'event':'GROUP_BOT_MESSAGE_SEEN','message_id':event.message.id}),flush=True)
            links=re.findall(r'https://t\\.me/[A-Za-z0-9_]+/[1-9][0-9]*',body)
            links += [e.url for e in (event.message.entities or []) if getattr(e,'url',None)]
            matches=[m.groups() for url in links if (m:=re.fullmatch(r'https://t\\.me/([A-Za-z0-9_]+)/([1-9][0-9]*)',url))]
            recognized=[(ch,mid) for ch,mid in matches if ch.lower() in {x.lower() for x in CHANNELS}]
            if len(recognized)!=1:
                print(json.dumps({'event':'GROUP_NEWS_SKIPPED','reason':'SOURCE_LINK_NOT_UNIQUE',
                    'recognized_links':len(recognized),'message_id':event.message.id}),flush=True)
                return
            name=next(x for x in CHANNELS if x.lower()==recognized[0][0].lower())
            source_id=recognized[0][1]
            # Use the group delivery timestamp as both causal timestamps.
            # It is NOT an original channel publication/first-receipt attestation.
        else:
            source_id=str(event.message.id)
        if not name or not body:return
        published=event.message.date.astimezone(timezone.utc)
        now=datetime.now(timezone.utc)
        row={'kind':'news','channel':name,'message_id':source_id,'revision':0,
             'published_at':published.isoformat(),'received_at':now.isoformat(),
             'available_at':now.isoformat(),'text':body}
        store(db,row)
        print(json.dumps({'event':'NEWS_STAGED','channel':name,'id':row['message_id']}),flush=True)
    try:
        while True:
            try:
                n=await asyncio.to_thread(deliver,dbpath,token)
                if n:print(json.dumps({'event':'NEWS_DELIVERY_ATTEMPTED','count':n}))
            except Exception as exc:
                print(json.dumps({'event':'NEWS_DELIVERY_RETRY','error_type':type(exc).__name__}))
            await asyncio.sleep(5)
    finally:
        await client.disconnect()
        db.close()

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--config',default=str(ROOT/'silver-news.env'))
    p.add_argument('--session',default=str(ROOT/'silver-news.session'))
    p.add_argument('--db',default=str(Path.home()/'mnq-research/silver-news-queue.sqlite'))
    p.add_argument('--login',action='store_true')
    p.add_argument('--group-id',help='Telegram signed peer ID of the existing competition group (no automatic joins)')
    p.add_argument('--list-groups',action='store_true',help='Print group titles and IDs only; no messages or credentials')
    p.add_argument('--probe-group',action='store_true',help='Inspect last 12 group messages metadata only, without storing or displaying news text')
    a=p.parse_args()
    asyncio.run(main(a))
