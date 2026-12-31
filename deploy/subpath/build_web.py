"""Apply a bounded mount overlay to a clean pinned source checkout, never the site at /."""
from pathlib import Path
import sys
root=Path(sys.argv[1])/'web'
here=Path(__file__).parent
def edit(name,a,b):
    path=root/name
    text=path.read_text()
    if a not in text: raise RuntimeError('Upstream changed: '+name)
    path.write_text(text.replace(a,b))

edit('rsbuild.config.ts','    output: {',"    output: {\n      assetPrefix: '/ai/',")
edit('src/main.tsx','const router = createRouter({',"const router = createRouter({\n  basepath: '/ai',")
edit('index.html','<head>','<head>\n    <script>\n'+(here/'storage.js').read_text()+'    </script>')
# Fail closed: never enumerate and clear unrelated web storage, even if scripting is restricted.
edit('src/lib/frontend-cache.ts','if (key && !PRESERVED_LOCAL_STORAGE_KEYS.has(key))',
     "if (key?.startsWith('newapi:') && !PRESERVED_LOCAL_STORAGE_KEYS.has(key))")
for f in ('src/lib/auth-session.ts','src/lib/http-client.ts'):
    edit(f,"baseURL: ''","baseURL: '/ai'")
edit('src/lib/http-client.ts',"'/sign-in'","'/ai/sign-in'")
edit('src/features/playground/hooks/use-stream-request.ts','new SSE(API_ENDPOINTS.CHAT_COMPLETIONS,',
     "new SSE('/ai' + API_ENDPOINTS.CHAT_COMPLETIONS,")
edit('src/features/usage-logs/api.ts',chr(96)+"$"+"{buildApiPath('/api/log', isAdmin)}/export?",
     chr(96)+"/ai$"+"{buildApiPath('/api/log', isAdmin)}/export?")
edit('src/features/channels/components/dialogs/ollama-models-dialog.tsx',"fetch('/api/","fetch('/ai/api/")
edit('src/features/task-plugins/lib/plugin-icon.ts',chr(96)+'/api/plugin/',chr(96)+'/ai/api/plugin/')
for f in ['src/lib/constants.ts','src/components/layout/components/footer.tsx']:
    edit(f,"'/logo.png'","'/ai/logo.png'")
edit('src/features/wallet/lib/ui.tsx',"src='/waffo-logo-","src='/ai/waffo-logo-")
edit('src/features/auth/components/legal-consent.tsx',"href='/","href='/ai/")
edit('src/features/wallet/lib/affiliate.ts','window.location.origin}/sign-up','window.location.origin}/ai/sign-up')
for f in ['src/lib/oauth.ts','src/features/auth/hooks/use-oauth-login.ts']:
    edit(f,'window.location.origin}/oauth/','window.location.origin}/ai/oauth/')
for f in ['src/lib/cookies.ts','src/components/ui/sidebar.tsx']:
    edit(f,'; path=/; max-age=', '; path=/ai/; secure; samesite=lax; max-age=')
edit('src/components/ui/sidebar.tsx',"'sidebar_state'","'newapi_ai_sidebar_state'")
edit('src/features/playground/components/message/message-error.tsx','window.open(MODEL_PRICING_SETTINGS_PATH,',
     "window.open('/ai' + MODEL_PRICING_SETTINGS_PATH,")
edit('src/features/auth/components/terms-footer.tsx',"href: '/","href: '/ai/")
