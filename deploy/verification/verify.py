from pathlib import Path
from client import execute
import resume

p=Path(__file__).parent
code=Path(resume.__file__).read_text().partition("if __name__==")[0]+(p/'health.py').read_text()
checks=set("""service isolated limits active_states ready protected_home secure_auth login refresh logout history
      privileged mfa auth_method pending_accounts quota expiry blacklist budgets group_status ungrouped restricted
      rates other pricing ratios key_state""".split())
execute(code.encode(),checks,checks|{'checksum','bundle','db','tls','setup','unavailable'},
        {'service','isolated','limits','ready','secure_auth','login','refresh','logout','history','pricing','ratios'})
