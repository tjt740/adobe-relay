"""Validate the new candidate in addition to the last reviewed source guard."""
from pathlib import Path
import subprocess
import sys
import json
import hashlib

CURRENT = '871822afc3d6b30d51a2abbbbbcddf5644cd5f89'
TARGET = 'c955e43e6b96b2f2cc5de57dc7d3a12e09a081eb'
RUN = '52793878005'
REVIEW = {
    'frontend/src/content/changelog/daily.ts',
    'frontend/src/i18n/locales/en/changelog.ts',
    'frontend/src/i18n/locales/zh/changelog.ts',
    'backend/internal/service/account_test_service.go',
    'backend/internal/service/account_test_service_openai_image_test.go',
}
def git(*args):
    return subprocess.check_output(['git',*args],text=True).strip()
def scope(expected, actual, change, operator):
    if expected != actual or set(change)!=REVIEW:
        raise ValueError('Candidate or file list differs from reviewed set')
    if not operator or any(not f.startswith('deploy/primary/account-status-unified-20261112/') for f in operator):
        raise ValueError('Operator must be isolated from all application and workflow files')
def main(revision):
    from retry_guard import validate_retry_guards
    narrow=git('diff','--name-only','f17fc13d02735d1739a1d9763d0025fd9704f50d',TARGET).splitlines()
    delta=git('diff','--name-only',TARGET,'HEAD').splitlines()
    scope(TARGET,revision,narrow,delta)
    if git('diff','--name-only',CURRENT,TARGET,'--','backend','frontend','Dockerfile','deploy/docker-entrypoint.sh','docs/legal','.dockerignore','.github/workflows/deploy-adobe-relay.yml').splitlines()!=sorted(REVIEW):
        raise ValueError('Application changed beyond approved image check')
    for filename,digest in json.loads(Path(__file__).with_name('image_candidate.json').read_text()).items():
        if hashlib.sha256(subprocess.check_output(['git','show',TARGET+':'+filename])).hexdigest()!=digest:
            raise ValueError(filename)
    validate_retry_guards(CURRENT,TARGET)
    print('Verified isolated OpenAI image test change and candidate',TARGET)
