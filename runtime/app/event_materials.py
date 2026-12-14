"""Freeze linked evidence into a seed document for MiroFish's document-upload step."""
from contextlib import closing
import json
import re
from .db import connect

UPSTREAM='7657031ac01184afe2cb220f5ee3545573b5e843'


def _props(node):
    try:
        value=json.loads(node['properties_json'] or '{}')
        return value if isinstance(value,dict) else {}
    except (ValueError,TypeError,KeyError):
        return {}


def remote_or_embedded_source(node,doc_id,all_nodes=()):
    """Resolve data-backend source documents or pinned claim quotes when not in local SQLite."""
    props=_props(node)
    identifier=props.get('source_record_id') or props.get('record_id')
    if identifier!=f'source-document:{doc_id}':
        return None
    expected_hash=props.get('content_hash') or props.get('archived_content_hash')
    remote=None
    try:
        from . import data_backend_client
        value=data_backend_client.request('/v1/records/'+identifier,timeout=8)
        if isinstance(value,dict) and value.get('record_id')==identifier and value.get('data_type')=='source_document':
            payload=value.get('payload')
            if isinstance(payload,dict) and str(payload.get('id'))==str(doc_id):
                remote=payload
    except BaseException:
        remote=None
    if remote and (not expected_hash or remote.get('content_hash')==expected_hash):
        body=(remote.get('body') or '').strip()
        if body:
            return {'id':doc_id,'title':remote.get('title') or node['label'],'body':body,
                    'source_url':remote.get('source_url') or node['source_url'] or props.get('source_url'),
                    'published_at':remote.get('published_at') or props.get('published_at') or node['observed_at'],
                    'captured_at':remote.get('captured_at') or props.get('acquired_at') or node['observed_at'],
                    'content_hash':remote.get('content_hash') or expected_hash or identifier}
    quotes=[]
    for item in all_nodes:
        item_props=_props(item)
        if item_props.get('source_record_id')==identifier:
            text=(item_props.get('body') or item['label'] or '').strip()
            if text and text not in quotes:
                quotes.append(text)
    body='\n\n'.join(quotes) or (props.get('body') or props.get('summary') or '').strip()
    if not body:
        return None
    return {'id':doc_id,'title':props.get('title') or node['label'],'body':body,
            'source_url':node['source_url'] or props.get('source_url'),
            'published_at':props.get('published_at') or node['observed_at'],
            'captured_at':props.get('acquired_at') or node['observed_at'],
            'content_hash':expected_hash or identifier}


def linked_content(db,doc,node):
    props=_props(node)
    content_hash=props.get('content_hash')
    if not content_hash:return {'title':doc['title'],'body':doc['body']}
    version=db.execute('SELECT title,body FROM source_document_versions WHERE document_id=? AND content_hash=? ORDER BY id DESC LIMIT 1',(doc['id'],content_hash)).fetchone()
    if version:return dict(version)
    return {'title':node['label'],'body':'该节点引用的正文版本未存入本地，请重新采集来源。'}


def export(graph_id):
    with closing(connect()) as db:
        graph=db.execute('SELECT * FROM event_graphs WHERE id=?',(graph_id,)).fetchone()
        if not graph:
            from . import on_demand_remote
            rem_bundle = on_demand_remote.get_remote_event_graph_payload(graph_id) if on_demand_remote.is_live_remote_enabled() else None
            if not rem_bundle:
                raise ValueError('事件图不存在')
            rg = rem_bundle['graph']
            output=[rg['title'],'研究问题：'+(rg.get('thesis') or ''),'']
            for n in rem_bundle.get('nodes') or []:
                body = (n.get('content') or '').strip()
                if body or n.get('node_type') in ('source', 'SOURCE', 'source_claim'):
                    output.extend([f"[节点 {n['id']}] {n['label']}", f"观测：{n.get('observed_at') or '未提供'}",
                                   '链接：'+(n.get('source_url') or ''), '正文：'+(body or n['label']), ''])
            return dict(filename=f'mirofish-seed-{graph_id}.txt',text='\n'.join(output),upstream_commit=UPSTREAM)
        nodes=db.execute('SELECT * FROM graph_nodes WHERE graph_id=? ORDER BY id',(graph_id,)).fetchall()
        output=[graph['title'],'研究问题：'+(graph['thesis'] or ''),'']
        seen=set()
        for node in nodes:
            match=re.fullmatch(r'source_documents:(\d+)',node['relational_ref'] or '')
            if match:
                doc_id=int(match[1])
                if doc_id in seen:continue
                doc=db.execute('SELECT * FROM source_documents WHERE id=?',(doc_id,)).fetchone()
                if doc:
                    seen.add(doc_id)
                    source=linked_content(db,doc,node)
                    output.extend([f"[来源 {doc['id']}] {source['title']}",f"发布：{doc['published_at'] or '未提供'}；入库：{node['observed_at']}",
                                   '链接：'+(doc['source_url'] or ''),'正文：'+(source['body'] or '本地仅有标题'), ''])
                    continue
                resolved=remote_or_embedded_source(node,doc_id,nodes)
                if resolved:
                    seen.add(doc_id)
                    output.extend([f"[来源 {doc_id}] {resolved['title']}",f"发布：{resolved['published_at'] or '未提供'}；入库：{node['observed_at']}",
                                   '链接：'+(resolved['source_url'] or ''),'正文：'+(resolved['body'] or '本地仅有标题'), ''])
            elif node['node_type']=='source_claim':
                props=_props(node)
                src=props.get('source') if isinstance(props.get('source'),dict) else {}
                doc_id=src.get('document_id') or node['id']
                if doc_id in seen:continue
                seen.add(doc_id)
                body=(props.get('quote') or props.get('body') or node['label'] or '').strip()
                output.extend([f"[来源 {doc_id}] {src.get('title') or node['label']}",
                               f"发布：{src.get('published_at') or node['observed_at'] or '未提供'}；入库：{src.get('acquired_at') or node['observed_at']}",
                               '链接：'+(src.get('source_url') or node['source_url'] or ''),'正文：'+body, ''])
    return dict(filename=f'mirofish-seed-{graph_id}.txt',text='\n'.join(output),upstream_commit=UPSTREAM)
