"""Versioned strategy configuration; revisions and running accounts are immutable."""
from contextlib import closing
import copy
import hashlib
import json
import uuid
from .db import connect, DATA_LAKE
from .research import utcnow

SCHEMA = '''
CREATE TABLE IF NOT EXISTS strategy_templates(
 id TEXT PRIMARY KEY,name TEXT NOT NULL,revision INTEGER NOT NULL,archived INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS strategy_template_versions(
 template_id TEXT NOT NULL,revision INTEGER NOT NULL,config_json TEXT NOT NULL,
 config_hash TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(template_id,revision));
CREATE TABLE IF NOT EXISTS workflow_paper_accounts(
 id TEXT PRIMARY KEY,name TEXT NOT NULL,template_id TEXT NOT NULL,template_revision INTEGER NOT NULL,
 config_json TEXT NOT NULL,status TEXT NOT NULL,notify INTEGER NOT NULL DEFAULT 0,
 start_date TEXT NOT NULL,through_date TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
 input_hashes_json TEXT NOT NULL DEFAULT '{}',result_json TEXT NOT NULL DEFAULT '{}',
 error TEXT,revision INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS workflow_paper_events(
 id INTEGER PRIMARY KEY,account_id TEXT NOT NULL,event_key TEXT NOT NULL,kind TEXT NOT NULL,
 payload_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(account_id,event_key));
'''


def dumps(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False)


def setup():
    with closing(connect()) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='strategy_templates'").fetchone()
    if not exists:
        from scripts.collect_subjective_stock_daily import backup
        backup(DATA_LAKE)
    with closing(connect()) as db,db:db.executescript(SCHEMA)


def validate_config(payload):
    from .backtest_workflow import validate_request
    value=copy.deepcopy(payload)
    value['request_key']='0'*32
    value=validate_request(value);value.pop('request_key')
    return value


def version(identifier, revision=None):
    with closing(connect()) as db:
        row=db.execute('''SELECT t.id,t.name,t.archived,v.revision,v.config_json,v.config_hash,v.created_at
         FROM strategy_templates t JOIN strategy_template_versions v ON v.template_id=t.id
         WHERE t.id=? AND v.revision=COALESCE(?,t.revision)''',(identifier,revision)).fetchone()
    if not row:raise ValueError('策略版本不存在')
    result=dict(row);result['config']=json.loads(result.pop('config_json'));return result


def payload():
    with closing(connect()) as db:
        rows=db.execute('SELECT * FROM strategy_templates ORDER BY updated_at DESC').fetchall()
        return {'templates':[dict(r,versions=[x[0] for x in db.execute('SELECT revision FROM strategy_template_versions WHERE template_id=? ORDER BY revision DESC',(r['id'],))]) for r in rows]}


def save(value):
    config=validate_config(value.get('config',{}));name=config['label']
    identifier=value.get('id') or uuid.uuid4().hex
    if not isinstance(identifier,str) or len(identifier)!=32:raise ValueError('策略标识无效')
    encoded=dumps(config);digest=hashlib.sha256(encoded.encode()).hexdigest();stamp=utcnow()
    with closing(connect()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT revision,archived FROM strategy_templates WHERE id=?',(identifier,)).fetchone()
        if old:
            if old['archived']:raise ValueError('已归档策略不能修改；请另存为新策略')
            if value.get('revision')!=old['revision']:raise ValueError('策略已被修改，请重新载入后保存')
            revision=old['revision']+1
            db.execute('UPDATE strategy_templates SET name=?,revision=?,updated_at=? WHERE id=?',(name,revision,stamp,identifier))
        else:
            if value.get('id'):raise ValueError('策略不存在')
            revision=1;db.execute('INSERT INTO strategy_templates VALUES(?,?,?,0,?,?)',(identifier,name,revision,stamp,stamp))
        db.execute('INSERT INTO strategy_template_versions VALUES(?,?,?,?,?)',(identifier,revision,encoded,digest,stamp))
    return version(identifier,revision)


def archive(identifier, archived):
    if type(archived) is not bool:raise ValueError('归档开关无效')
    with closing(connect()) as db,db:
        if not db.execute('UPDATE strategy_templates SET archived=?,updated_at=? WHERE id=?',(int(archived),utcnow(),identifier)).rowcount:raise ValueError('策略不存在')
    return payload()
