"""Interactive owner provisioning; passwords are never command-line arguments."""
import argparse
import getpass
import json
import sqlite3
import os
import secrets
from app import main as tracker
from app.auth import AuthStore

def provision(username, password, confirmation, reset=False):
    if password != confirmation:
        raise ValueError('Passphrases do not match.')
    tracker.initialize()
    AuthStore(tracker.connect).set_owner(username,password,reset=reset)

def pair_companion(kind="companion"):
    tracker.DATA.mkdir(parents=True,exist_ok=True)
    path=tracker.DATA/(kind+'.token')
    # Replacing this file explicitly revokes the previous companion on app restart.
    descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(descriptor,'w') as file:
        file.write(secrets.token_urlsafe(32))
    return path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--username')
    parser.add_argument('--status',action='store_true')
    parser.add_argument('--pair-host',action='store_true')
    parser.add_argument('--snapshot',help='Write a consistent full SQLite snapshot inside the data volume.')
    parser.add_argument('--reset',action='store_true',help='Replace owner credentials and revoke all browser sessions.')
    parser.add_argument('--pair-companion',action='store_true',help='Create/rotate the scoped Windows companion token; restart Athena afterwards.')
    args=parser.parse_args()
    if args.status:
        print(json.dumps({'configured':AuthStore(tracker.connect).configured()}));return
    if args.snapshot:
        destination=tracker.DATA/args.snapshot
        if destination.parent!=tracker.DATA or destination.exists() or not destination.name.endswith('.sqlite3'):parser.error('Choose a new .sqlite3 filename inside the data directory.')
        with tracker.connect() as source,sqlite3.connect(destination) as target:source.backup(target)
        os.chmod(destination,0o600)
        print('Consistent snapshot saved. Protect it: it contains owner credentials and work data.');return
    if args.pair_host:
        print('Host token written to '+str(pair_companion('host')));return
    if args.pair_companion:
        path=pair_companion()
        print(f'Companion token written to {path}. Copy securely to the Windows host; restart Athena to apply.')
        return
    if not args.username:
        parser.error('--username is required for owner provisioning')
    password=getpass.getpass('New owner passphrase: ')
    confirmation=getpass.getpass('Repeat passphrase: ')
    try:
        provision(args.username,password,confirmation,args.reset)
    except ValueError as exc:
        parser.exit(1,str(exc)+'\n')
    print('Owner configured. Browser sessions were revoked. Start/restart Athena to sign in.')

if __name__=='__main__': main()
