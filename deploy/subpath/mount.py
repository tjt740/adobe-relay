import base64
from pathlib import Path
from hashlib import sha256
from driver import launch

body=(Path('verified-web')/'frontend.tar.gz').read_bytes()
manifest="digest="+repr(sha256(body).hexdigest())+"\npayload="+repr(base64.b64encode(body))+"\n"
checks="primary anonymous authorized login logout origin refresh revoked scope spa page canonical asset settings"
launch("bridge.py",checks,checks,manifest,"unpack site collision state already size archive digest assets loopback template prepare internal nginx client auth models rollback "+checks)
