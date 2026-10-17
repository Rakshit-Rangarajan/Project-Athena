"""Windows session companion. Run outside Podman with Python including tkinter."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import tkinter as tk
from urllib.request import Request, build_opener, ProxyHandler
from urllib.parse import urlencode

class Companion:
    def __init__(self, root, port):
        self.root, self.base = root, f'http://127.0.0.1:{port}'
        self.http = build_opener(ProxyHandler({}))
        token_path=os.environ.get('ASSISTANT_COMPANION_TOKEN_FILE')
        self.token=Path(token_path).read_text().strip() if token_path else ''
        self.windows, self.last_sound = {}, {}
        self.status = tk.StringVar(value='Connecting to Athena…')
        tk.Label(root, textvariable=self.status).pack(padx=20,pady=20)
        root.title('Athena notification companion')
        self.poll()

    def request(self, path, fields=None):
        data = urlencode(fields).encode() if fields is not None else None
        headers={'Authorization':'Bearer '+self.token} if self.token else {}
        with self.http.open(Request(self.base+path,data=data,headers=headers),timeout=3) as response:
            body = response.read(200000)
        return json.loads(body) if fields is None else None

    def act(self, alert, action):
        try:
            token=self.request('/companion-token')['csrf']
            self.request('/alert-action',{'csrf':token,'id':alert['id'],'deadline':alert['deadline'],'action':action})
        except Exception:
            self.status.set('Action failed; alert remains active. Check Athena connection.')
            return
        self.poll(schedule=False)

    def poll(self, schedule=True):
        try:
            snapshot=self.request('/alerts')
            live={(a['id'],a['deadline']):a for a in snapshot['alerts']}
            for key in list(self.windows):
                if key not in live:
                    self.windows.pop(key).destroy(); self.last_sound.pop(key,None)
            sound=False
            for key,alert in live.items():
                if key not in self.windows:
                    window=tk.Toplevel(self.root); window.title('Athena — overdue commitment')
                    tk.Label(window,text=alert['title'],wraplength=400).pack(padx=20,pady=20)
                    tk.Button(window,text='Dismiss alert',command=lambda a=alert:self.act(a,'dismiss')).pack(pady=5)
                    button=tk.Button(window,command=lambda a=alert:self.act(a,'snooze'));button.pack(pady=5)
                    window.snooze_button=button
                    window.protocol('WM_DELETE_WINDOW',lambda a=alert:self.act(a,'dismiss'))
                    self.windows[key]=window
                self.windows[key].snooze_button.configure(text=f"Snooze {snapshot['snooze_minutes']} minutes")
                now=time.monotonic()
                if now-self.last_sound.get(key,float('-inf'))>=snapshot['repeat_minutes']*60:
                    self.last_sound[key]=now; sound=True
            if sound:
                import winsound
                winsound.PlaySound('SystemExclamation',winsound.SND_ALIAS|winsound.SND_ASYNC)
            self.status.set(f'Connected — {len(live)} active overdue alerts')
        except Exception:
            self.status.set('Athena unavailable; reconnecting. Existing alerts remain visible.')
        finally:
            if schedule:self.root.after(5000,self.poll)

if __name__=='__main__':
    if sys.platform!='win32':raise SystemExit('This companion supports Windows only.')
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=49173)
    args=parser.parse_args()
    if not 1<=args.port<=65535:parser.error('Invalid port')
    root=tk.Tk();Companion(root,args.port);root.mainloop()

