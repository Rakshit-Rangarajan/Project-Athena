"""Local MCP inventory/discovery and one explicit read-only evidence sync."""
import argparse
import json
import sqlite3
from app import main as tracker
from app.mcp_config import load_server,read_json,server_entries
from app.mcp_stdio import StdioClient
from app.mcp_sync import sync_once

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('inventory','discover','sync'))
    parser.add_argument('--config',required=True,help='Explicit local Claude Code JSON path; never uploaded.')
    parser.add_argument('--project',help='Exact projects key if using a project-scoped .claude.json entry.')
    parser.add_argument('--server')
    parser.add_argument('--profile',help='Local JSON mapping and approved read-tool names for sync.')
    parser.add_argument('--timeout',type=float,default=10)
    args=parser.parse_args()
    try:
        if args.action=='inventory':
            entries=server_entries(args.config,args.project)
            output=[{'name':name,'transport':entry.get('type','http' if 'url' in entry else 'stdio')} for name,entry in entries.items()]
        else:
            if not args.server:raise ValueError('--server is required for discovery or sync.')
            server=load_server(args.config,args.server,args.project)
            factory=lambda:StdioClient(server,tracker.identity()['agent_name'],args.timeout)
            if args.action=='discover':
                with factory() as client:output={'server':args.server,'tools':client.list_tools()}
            else:
                if not args.profile:raise ValueError('--profile is required before any sync tool can be called.')
                profile=read_json(args.profile)
                tracker.initialize()
                output={'counts':sync_once(tracker.connect,factory,profile)}
    except (ValueError,OSError,sqlite3.Error):
        # Configuration, server output and exceptions can contain credentials or work data.
        parser.exit(1,'MCP operation failed. Check the local configuration, supported transport/version, mapping and authentication. No raw server output or credentials were printed.\n')
    print(json.dumps(output,ensure_ascii=False))

if __name__=='__main__':main()
