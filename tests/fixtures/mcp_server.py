"""Deterministic local test server. Never connects to Outlook or any network."""
import json
import sys
import time

mode=sys.argv[1] if len(sys.argv)>1 else 'normal'
def reply(identifier,result):
    print(json.dumps({'jsonrpc':'2.0','id':identifier,'result':result}),flush=True)

for line in sys.stdin:
    message=json.loads(line)
    method=message.get('method')
    if 'id' not in message or method in ('ping','sampling/createMessage') and message.get('id') in ('ping-1','sample-1'):
        continue
    if method=='initialize':
        if mode=='hang':time.sleep(10)
        if mode=='bad-json':print('not-json',flush=True);continue
        if mode=='unsupported':reply(message['id'],{'protocolVersion':'2099-01-01','capabilities':{'tools':{}}});continue
        reply(message['id'],{'protocolVersion':'2025-06-18','capabilities':{'tools':{}},'serverInfo':{'name':'fixture','version':'1'}})
    elif method=='tools/list':
        print(json.dumps({'jsonrpc':'2.0','method':'notifications/message','params':{'data':'ignored'}}),flush=True)
        print(json.dumps({'jsonrpc':'2.0','id':'ping-1','method':'ping'}),flush=True)
        print(json.dumps({'jsonrpc':'2.0','id':'sample-1','method':'sampling/createMessage','params':{}}),flush=True)
        reply(message['id'],{'tools':[{'name':'read_records','inputSchema':{'type':'object'},'annotations':{'readOnlyHint':True}}]})
    elif method=='tools/call':
        if mode=='tool-error':reply(message['id'],{'isError':True,'content':[{'type':'text','text':'private server detail'}]});continue
        reply(message['id'],{'structuredContent':{'items':[{'id':'mail-1','body':'Please follow up on the report.','at':'2026-10-17T10:00:00+00:00','url':'https://outlook.example/item/1'}],'next':'cursor-2'}})
