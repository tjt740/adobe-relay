from pathlib import Path
import resume
from client import execute
folder=Path(__file__).parent
base_source=Path(resume.__file__).read_text().partition("if __name__==")[0]+(folder/'host.py').read_text()
def launch(operation,allowed,required,extra='',errors=''):
    code=base_source+'\n'+extra+'\n'+(folder/operation).read_text()
    execute(code.encode(),set(allowed.split()),set(('bundle checksum service config future '+errors).split()),set(required.split()))
