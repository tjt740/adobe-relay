from pathlib import Path
from client import execute
import resume
prefix=Path(resume.__file__).read_text().partition("if __name__==")[0]
p=Path(__file__).parent
sql=(p/'api_only.sql').read_text()
code=prefix+'\nmigration='+repr(sql)+'\n'+(p/'relay.py').read_text()
checks={'roles','coverage','model_access','service'}
execute(code.encode(),checks,checks|{'checksum','unavailable','policy','apply','ineligible','verify','bundle'},checks)
