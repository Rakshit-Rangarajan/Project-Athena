"""HTTP-only backend test client, independent of the optional native host runtime."""
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlencode


def request(config,path,payload=None):
    token=Path(config['token_file']).read_text().strip()
    request=urllib.request.Request(config['url']+path,None if payload is None else json.dumps(payload).encode(),{'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request,timeout=3) as response:return json.loads(response.read())


def upload(config,provider,records,cursor='',expected_cursor=None):
    payload={'provider':provider,'records':records,'cursor':cursor}
    if expected_cursor is not None:payload['expected_cursor']=expected_cursor
    return request(config,'/host/ingest',payload)


def checkpoint(config,provider):
    return request(config,'/host/checkpoint?'+urlencode({'provider':provider}))['cursor']
