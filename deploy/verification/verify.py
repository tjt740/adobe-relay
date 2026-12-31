from pathlib import Path
from client import execute
import resume
prefix=Path(resume.__file__).read_text().partition("if __name__==")[0]
checks=set("""service ungrouped_policy operator_only users_covered routes_available all_customers provider_auth
    catalog_scope provider_limit connection catalog routes_listed models_listed""".split())
execute((prefix+Path(__file__).with_name('probe.py').read_text()).encode(),checks,
        checks|{'checksum','unavailable','policy','compatibility','upstream','bundle'},{'service'})
