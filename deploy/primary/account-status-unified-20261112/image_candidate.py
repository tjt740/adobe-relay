"""Validate the new candidate in addition to the last reviewed source guard."""
from pathlib import Path
import subprocess
import sys
import json
import hashlib

CURRENT = '3b32af5482f4cf12a9fb92392be36384bfbb4e14'
TARGET = '40080e41b2fc81d23393b8c554c7c3d1cf4da74c'
RUN = '52939869643'
REVIEW = {
    "backend/internal/service/openai_images.go",
    "backend/internal/service/openai_images_official_params.go",
    "backend/internal/service/openai_images_official_params_test.go",
    "frontend/src/content/changelog/daily.ts",
    "frontend/src/i18n/locales/en/changelog.ts",
    "frontend/src/i18n/locales/zh/changelog.ts",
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
    narrow=git('diff','--name-only',CURRENT,TARGET).splitlines()
    if git('rev-parse',TARGET+'^')!=CURRENT or git('rev-parse',TARGET+'^{tree}')!='ddd4f11558183d16c364d998e3dacd7a4e964b4c':
        raise ValueError('Unreviewed baseline or tree')
    delta=git('diff','--name-only',TARGET,'HEAD').splitlines()
    scope(TARGET,revision,narrow,delta)
    if git('diff','--name-only',CURRENT,TARGET,'--','backend','frontend','Dockerfile','deploy/docker-entrypoint.sh','docs/legal','.dockerignore','.github/workflows/deploy-adobe-relay.yml').splitlines()!=sorted(REVIEW):
        raise ValueError('Application changed beyond approved image compatibility changes')
    for filename,digest in json.loads(Path(__file__).with_name('image_candidate.json').read_text()).items():
        if hashlib.sha256(subprocess.check_output(['git','show',TARGET+':'+filename])).hexdigest()!=digest:
            raise ValueError(filename)
    validate_retry_guards(CURRENT,TARGET)
    print('Verified isolated image request compatibility change and candidate',TARGET)
