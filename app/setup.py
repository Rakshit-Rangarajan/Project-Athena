"""Guided Podman setup, native host configuration and recoverable lifecycle commands."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from app.mcp_config import read_json

ROOT=Path(__file__).resolve().parents[1]
NAME='athena'
VOLUME='athena-data'
IMAGE='localhost/athena:local'
LABEL='io.project-athena.managed'
PORT=49173

def run(arguments,capture=False):
    return subprocess.run(['podman',*arguments],check=True,text=True,capture_output=capture,cwd=ROOT)

def ensure_engine():
    if not shutil.which('podman'):raise ValueError('Install Podman Desktop first: https://podman-desktop.io/downloads . Then rerun Setup.cmd.')
    if platform.system() in ('Windows','Darwin'):
        machines=json.loads(run(['machine','list','--format','json'],True).stdout)
        if not machines:run(['machine','init'])
        if not any(machine.get('Running') for machine in machines):run(['machine','start'])
    run(['info'],True)

def managed():
    result=subprocess.run(['podman','container','exists',NAME],capture_output=True,cwd=ROOT)
    if result.returncode==1:return False
    if result.returncode!=0:raise ValueError('Cannot inspect the Podman container. Check podman info.')
    label=run(['inspect','--format','{{ index .Config.Labels "'+LABEL+'" }}',NAME],True).stdout.strip()
    if label!='true':raise ValueError('An unrelated container is named athena. Rename it before setup; it was not changed.')
    return True

def volume_command(*args,interactive=False):
    return run(['run','--rm',*(['-it'] if interactive else []),'-v',VOLUME+':/data',IMAGE,'python','-m','app.manage_owner',*args],not interactive)

def start_new():
    run(['run','-d','--name',NAME,'--label',LABEL+'=true','--restart','unless-stopped','--read-only','--tmpfs','/tmp:rw,noexec,nosuid,size=16m','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','-p',f'127.0.0.1:{PORT}:{PORT}','-v',VOLUME+':/data',IMAGE])

def wait_ready():
    from app.host import NoRedirect
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    for _ in range(20):
        try:
            with opener.open(f'http://127.0.0.1:{PORT}/health',timeout=2) as response:
                if json.loads(response.read(1000)).get('status')=='ok':return
        except (OSError,ValueError):pass
        time.sleep(1)
    raise ValueError('App did not become healthy. Run Setup.cmd doctor; existing data was preserved.')

def private_file(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    # POSIX permissions and a per-user NTFS ACL on Windows; no Everyone grant.
    if platform.system()=='Windows' and path.parent.name=='Athena':
        user=subprocess.run(['whoami'],check=True,capture_output=True,text=True).stdout.strip()
        subprocess.run(['icacls',str(path.parent),'/inheritance:r','/grant:r',user+':(OI)(CI)F'],check=True,capture_output=True)
    descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(descriptor,'w',encoding='utf-8') as file:file.write(text)
    os.chmod(path,0o600)
    if platform.system()=='Windows':
        user=subprocess.run(['whoami'],check=True,capture_output=True,text=True).stdout.strip()
        subprocess.run(['icacls',str(path),'/inheritance:r','/grant:r',user+':F'],check=True,capture_output=True)

def configure(directory):
    path=directory/'host.json'
    if path.exists() and input('Replace existing host settings? [y/N] ').strip().lower()!='y':return
    config={'url':f'http://127.0.0.1:{PORT}','token_file':str(directory/'host.token'),'ai':'off','transport':'stdio'}
    provider=input('AI provider: off, vertex, ollama [off]: ').strip().lower() or 'off'
    if provider not in ('off','vertex','ollama'):raise ValueError('Choose off, vertex or ollama.')
    config['ai']=provider
    if provider=='vertex':
        config['vertex']={key:input(label).strip() for key,label in [('project','Google Cloud project ID: '),('region','Vertex region (for example us-east5): '),('model','Exact approved Vertex model ID (pin a version): ')]}
        from app.claude_bridge import vertex_environment
        vertex_environment(config['vertex'])
        print('Authenticate on this host: gcloud auth application-default login . In Claude Code use /login or /setup-vertex, then /status to verify Vertex/project/model. MCP servers require their own authentication.')
    if provider=='ollama':
        config['model']=input('Installed Ollama model name: ').strip()
        if not config['model']:raise ValueError('Choose an installed model.')
    mcp=input('Claude MCP JSON file path (blank to configure later): ').strip().strip('"')
    if mcp:
        from app.mcp_config import server_entries
        project=input('Exact projects scope key (blank for mcpServers at root): ').strip() or None
        entries=server_entries(mcp,project)
        print('Available server names: '+', '.join(entries))
        server=input('Server name: ').strip()
        if server not in entries:raise ValueError('Select an existing server.')
        config.update(mcp_config=str(Path(mcp).resolve()),mcp_project=project,server=server)
        transport=input('Transport: stdio or claude [stdio]: ').strip() or 'stdio'
        if transport not in ('stdio','claude') or (transport=='claude' and provider!='vertex'):raise ValueError('Claude transport requires the Vertex provider.')
        config['transport']=transport
    private_file(path,json.dumps(config,indent=2)+'\n')
    print('Host settings saved. Review a read-tool mapping before running Host.cmd sync --profile PATH. AI is invoked only by Host.cmd reason or the selected Claude MCP transport.')

def install(directory,upgrade=False):
    ensure_engine()
    exists=managed()
    if exists and not upgrade:
        run(['start',NAME]);wait_ready();print('Existing Athena started. Use Setup.cmd upgrade to rebuild, or configure to change host settings.');return
    run(['build','-t',IMAGE,'.'])
    result=subprocess.run(['podman','volume','exists',VOLUME],capture_output=True,cwd=ROOT)
    if result.returncode==1:run(['volume','create',VOLUME])
    elif result.returncode!=0:raise ValueError('Cannot inspect persistent volume.')
    if exists:
        stamp='before-upgrade-'+str(time.time_ns())+'.sqlite3'
        run(['exec',NAME,'python','-m','app.manage_owner','--snapshot',stamp])
        run(['stop',NAME]);run(['rm',NAME])
    configured=json.loads(volume_command('--status').stdout)['configured']
    if not configured:
        username=input('Choose your local owner login name: ').strip()
        volume_command('--username',username,interactive=True)
    volume_command('--pair-host')
    # Copy from a temporary stopped container; no token is placed in command arguments.
    run(['create','--name','athena-pair','-v',VOLUME+':/data',IMAGE])
    try:
        directory.mkdir(parents=True,exist_ok=True)
        private_file(directory/'host.token','')
        run(['cp','athena-pair:/data/host.token',str(directory/'host.token')])
        private_file(directory/'host.token',(directory/'host.token').read_text())
    finally:run(['rm','athena-pair'])
    start_new();wait_ready()
    if not (directory/'host.json').exists():configure(directory)
    print(f'Athena is ready: http://127.0.0.1:{PORT} . Sign in with your local owner account.')
    webbrowser.open(f'http://127.0.0.1:{PORT}')

def startup(enable):
    if platform.system()!='Windows':raise ValueError('Startup registration is Windows-only. Use your OS user service to run python -m app.setup start.')
    folder=Path(os.environ['APPDATA'])/'Microsoft/Windows/Start Menu/Programs/Startup'
    path=folder/'ProjectAthena.cmd'
    if enable:
        command=subprocess.list2cmdline([sys.executable,'-m','app.setup','start'])
        if any(c in str(ROOT)+command for c in '%!\r\n'):raise ValueError('Startup paths may not contain batch expansion characters.')
        private_file(path,'@echo off\ncd /d "'+str(ROOT)+'"\n'+command+'\n')
    else:path.unlink(missing_ok=True)

def doctor(directory):
    report={'python':platform.python_version(),'podman':bool(shutil.which('podman')),'claude':bool(shutil.which('claude')),'gcloud':bool(shutil.which('gcloud')),'host_config':(directory/'host.json').exists(),'host_token':(directory/'host.token').exists()}
    if report['podman']:
        try:report['container']=run(['inspect','--format','{{.State.Status}}',NAME],True).stdout.strip()
        except subprocess.SubprocessError:report['container']='unavailable'
    print(json.dumps(report,indent=2));print('No credentials were inspected. For Vertex run claude /status interactively; for MCP authorization run claude mcp list.')
    return report

def main():
    if sys.version_info<(3,11):
        print('Install Python 3.11 or newer before running setup.',file=sys.stderr);return 1
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',nargs='?',default='install',choices=('install','upgrade','start','stop','configure','doctor','startup-on','startup-off','backup'))
    args=parser.parse_args()
    directory=Path(os.environ.get('LOCALAPPDATA',Path.home()/'.config'))/'Athena'
    try:
        if args.action in ('install','upgrade'):install(directory,args.action=='upgrade')
        elif args.action=='configure':configure(directory)
        elif args.action=='doctor':doctor(directory)
        elif args.action.startswith('startup-'):startup(args.action=='startup-on')
        else:
            ensure_engine()
            if not managed():raise ValueError('Run setup before managing Athena.')
            if args.action=='backup':
                name='snapshot-'+str(time.time_ns())+'.sqlite3'
                run(['exec',NAME,'python','-m','app.manage_owner','--snapshot',name])
                destination=directory/name;private_file(destination,'')
                run(['cp',NAME+':/data/'+name,str(destination)])
                os.chmod(destination,0o600)
                print('Full backup saved: '+str(destination))
            else:
                run([args.action,NAME])
                if args.action=='start':wait_ready()
    except (ValueError,OSError,KeyError,subprocess.SubprocessError):
        print('Setup stopped. Data volume was preserved. Check Podman/host configuration with Setup.cmd doctor. No secrets were printed by Athena.',file=sys.stderr);return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
