"""Single-use retrieval of a sealed receipt on the existing isolated TLS listener.
The private key and the random claim stay with the operator. The CI runner only sees fixed
status flags. No credential or sealed payload goes through CI or the primary site.
"""
import base64
import fcntl
import hmac
import http.server
import tempfile
import threading
from hashlib import sha256
from pathlib import Path

phase='state'
def issue():
    global phase
    lock=open(root/'install.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    before=app.baseline()
    receipt=root/'admin-login'
    if not trusted(receipt) or receipt.stat().st_mode&0o077 or not 16<receipt.stat().st_size<256: stop('key')
    if (root/'RECEIPT_COLLECTED').exists(): stop('state')
    phase='encryption'
    with tempfile.NamedTemporaryFile(dir=root) as fp:
        fp.write(recipient.encode('ascii'))
        fp.flush()
        result=subprocess.run(['openssl','pkeyutl','-encrypt','-pubin','-inkey',fp.name,'-in',str(receipt),
                   '-pkeyopt','rsa_padding_mode:oaep','-pkeyopt','rsa_oaep_md:sha256','-pkeyopt','rsa_mgf1_md:sha256'],
                   capture_output=True,timeout=5,check=True)
        if len(result.stdout)!=384: stop('encryption')
        envelope=base64.b64encode(result.stdout)
    phase='listener'
    edge_id=app.compose('ps','-q','edge')
    edge_ip=app.ip('edge')
    bridge=app.unique_info(edge_id,'{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}')
    if not re.fullmatch(r'\d+\.\d+\.\d+\.\d+',bridge) or not edge_ip: stop('listener')
    finished=threading.Event()
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def setup(self):
            super().setup()
            self.connection.settimeout(4)
        def do_GET(self):
            match=re.fullmatch('/setup-receipt/([0-9a-f]{64})',self.path)
            if (self.client_address[0]!=edge_ip or not match or finished.is_set()
                    or not hmac.compare_digest(sha256(match[1].encode('ascii')).hexdigest(),claim_digest)):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type','text/plain; charset=us-ascii')
            self.send_header('Content-Length',str(len(envelope)))
            self.send_header('Cache-Control','private, no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Content-Type-Options','nosniff')
            self.end_headers()
            self.wfile.write(envelope)
            self.wfile.flush()
            finished.set()
    with http.server.HTTPServer((bridge,0),Handler) as server:
        server.timeout=1
        server.handle_error=lambda *args: None
        phase='edge'
        conf=root/'edge.conf'
        content=conf.read_text()
        if content!=(code/'edge.conf').read_text() or content.count('    location / {')!=1: stop('state')
        transient="""    location ^~ /setup-receipt/ {
      access_log off;
      error_log /dev/null crit;
      proxy_pass_request_headers off;
      proxy_pass_request_body off;
      proxy_set_header Content-Length "";
      proxy_pass http://%s:%d;
      proxy_read_timeout 6s;
    }
"""%(bridge,server.server_port)
        def update(value):
            # Keep the inode of the existing read-only bind mount.
            conf.write_text(value)
            app.compose('exec','-T','edge','nginx','-t')
            app.compose('exec','-T','edge','nginx','-s','reload')
        try:
            update(content.replace('    location / {',transient+'    location / {'))
            end=time.monotonic()+200
            while not finished.is_set() and time.monotonic()<end:
                server.handle_request()
        finally:
            phase='cleanup'
            update(content)
            if conf.read_text()!=content: stop('cleanup')
    if not finished.is_set(): stop('expired')
    app.write('RECEIPT_COLLECTED',str(int(time.time())))
    if app.baseline()!=before: stop('service')
    print('OK sealed received restored unchanged')
try:
    issue()
except Exception:
    stop(phase)
