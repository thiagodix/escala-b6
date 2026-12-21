# Testes automáticos do Fervor (rodam no GitHub a cada atualização e podem rodar no computador).
# Uso: python3 tools/tests/run.py   (precisa de: pip install playwright && python -m playwright install chromium)
# Tudo é simulado: nenhum dado real é alterado e nenhuma chamada sai para o Supabase, Cifra Club ou YouTube.
import json, os, re, sys, subprocess, threading, functools, http.server, tempfile
from playwright.sync_api import sync_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
HERE = os.path.dirname(os.path.abspath(__file__))
FAIL = []
def ok(cond, name, info=''):
    print(('✔ ' if cond else '✘ ') + name + (f' — {info}' if info and not cond else ''))
    if not cond: FAIL.append(name)

# 0) o app.html precisa ser exatamente a junção dos módulos de tools/src
r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'montar.py'), '--check'], capture_output=True, text=True)
ok(r.returncode == 0, 'módulos de tools/src conferem com tools/app.html', r.stdout[-200:])

# 0b) CSS: não deixa crescer a pilha de regras sobrepostas (limites = situação de hoje; só podem diminuir)
import glob, collections
_css = ''.join(open(f, encoding='utf-8').read() for f in sorted(glob.glob(os.path.join(ROOT, 'tools', 'src', '0[0-4]_*.html'))))
_css = re.sub(r'/\*.*?\*/', '', _css, flags=re.S)
_imp = _css.count('!important')
_sel = collections.Counter(x.strip() for x, _ in re.findall(r'(?m)^([^{}@\n][^{}\n]*)\{([^{}]*)\}', _css))
_dup = sum(1 for k, n in _sel.items() if n > 1)
ok(_imp <= 251, f'CSS: no máximo 251 usos de !important (hoje {_imp})')
ok(_dup <= 43, f'CSS: no máximo 43 seletores repetidos (hoje {_dup})')

# 0c) compatibilidade com Safari 15 (iPad Air 2 / iOS 15): nada de lookbehind em regex nem de bloco "static {}" (derrubam o app inteiro)
_js = open(os.path.join(ROOT, 'tools', 'app.html'), encoding='utf-8').read()
_ruim = re.findall(r'\(\?<[=!]|static\s*\{|\.findLast\(|\.toSorted\(|\.toReversed\(|structuredClone\(|Object\.groupBy|AbortSignal\.timeout|Promise\.withResolvers|Array\.fromAsync|[\w\)\]]\.at\(-?\d', _js)
ok(not _ruim, 'compatível com Safari 15 (iPad antigo): sem recursos novos demais', str(sorted(set(_ruim))[:5]))

# 1) sintaxe do JavaScript das páginas
for f in ['index.html']:
    s = open(os.path.join(ROOT, f), encoding='utf-8').read()
    for i, sc in enumerate(re.findall(r'<script>([\s\S]*?)</script>', s)):
        t = tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8'); t.write(sc); t.close()
        r = subprocess.run(['node', '--check', t.name], capture_output=True, text=True); os.unlink(t.name)
        ok(r.returncode == 0, f'sintaxe {f} bloco {i+1}', r.stderr[-300:])
for f in ['app.js', 'sw.js', 'tools/shim.js', 'tools/sbshim.js', 'tools/role.js']:
    p = os.path.join(ROOT, f)
    if os.path.exists(p):
        r = subprocess.run(['node', '--check', p], capture_output=True, text=True); ok(r.returncode == 0, f'sintaxe {f}', r.stderr[-300:])

class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=ROOT))
PORT = srv.server_address[1]; threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f'http://127.0.0.1:{PORT}'

# dados de teste (nomes fictícios); o site em si não publica mais nenhum dado: o acesso exige login
PUB = json.load(open(os.path.join(HERE, 'fixtures', 'pub-teste.json'), encoding='utf-8'))
# os testes não podem depender de "hoje": se os cultos de exemplo já passaram, desloca as datas em semanas inteiras (o dia da semana não muda)
def _shift_pub():
    import datetime as _d
    ls = {k: json.loads(v['j']) for k, v in PUB.items() if k.startswith('l_') or k.startswith('e_')}
    ds = [o.get('date') for o in ls.values() if o.get('date')]
    if not ds: return
    mx = _d.date.fromisoformat(max(ds)); hoje = _d.date.today()
    if mx >= hoje + _d.timedelta(days=7): return
    n = -(-((hoje + _d.timedelta(days=7)) - mx).days // 7) * 7
    mv = lambda t: (_d.date.fromisoformat(t) + _d.timedelta(days=n)).isoformat()
    for k, o in ls.items():
        for f in ('date', 'ensData'):
            if o.get(f): o[f] = mv(o[f])
        PUB[k]['j'] = json.dumps(o, ensure_ascii=False)
_shift_pub()
import unicodedata
def _nz(x): return ''.join(c for c in unicodedata.normalize('NFD', str(x or '').lower()) if unicodedata.category(c) != 'Mn').strip()
_G = set()
for _k, _v in PUB.items():
    if _k.startswith('l_'):
        _j = json.loads(_v['j']); _G.add((_j.get('date'), _nz(_j.get('place')), _nz(_j.get('turno')), _nz(_j.get('name'))) if _j.get('date') else _k)
NL = len(_G)  # cultos duplicados (mesmo dia/local/horário) aparecem como um só
STUB = open(os.path.join(HERE, 'stub.js'), encoding='utf-8').read()
CC = open(os.path.join(HERE, 'cifra_exemplo.html'), encoding='utf-8').read()
SOLR = {'response': {'docs': [{'txt': 'Canção de Teste', 'art': 'Grupo Exemplo', 'dns': 'grupo-exemplo', 'url': 'cancao-de-teste', 'imgm': ''}]}}
XSS = '"><img src=x onerror="window.__x=1"><svg onload=window.__x=2>'

def ctx_of(b, w=390, h=844):
    c = b.new_context(viewport={'width': w, 'height': h}, service_workers='block')
    c.route('**/fonts.googleapis.com/**', lambda r: r.abort()); c.route('**/i.ytimg.com/**', lambda r: r.abort())
    c.route('https://r.jina.ai/**', lambda r: r.fulfill(status=200, content_type='text/plain' if r.request.url.endswith('imprimir.html') else 'text/html', body='[Ritmo] 72 bpm' if r.request.url.endswith('imprimir.html') else CC, headers={'access-control-allow-origin': '*'}))
    c.route('https://solr.sscdn.co/**', lambda r: r.fulfill(status=200, content_type='application/json', body=json.dumps(SOLR), headers={'access-control-allow-origin': '*'}))
    c.route('https://www.youtube.com/oembed**', lambda r: r.fulfill(status=200, content_type='application/json', body=json.dumps({'title': 'Grupo Exemplo - Canção de Teste (Ao Vivo)', 'author_name': 'Grupo Exemplo'}), headers={'access-control-allow-origin': '*'}))
    return c

def band_ctx(b, extra=''):
    # visão da banda LOGADA: Supabase simulado com uma pessoa já com sessão e senha própria
    c = ctx_of(b)
    c.route('**/vendor/supabase.min.js', lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB))
    c.route(lambda u: 'cdn.jsdelivr.net' in u and 'supabase' in u, lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB, headers={'access-control-allow-origin': '*'}))
    c.route('**/vendor/manifest.json', lambda r: r.fulfill(status=200, content_type='application/json', body='{}'))
    c.route('**/*.supabase.co/**', lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
    M = {'id': 'm1', 'nome': 'Pessoa Teste', 'funcoes': [], 'fixo': True, 'ativo': True, 'user_id': 'ub', 'email': 'banda@teste.local'}
    DBb = {'users': [{'id': 'ub', 'email': 'banda@teste.local', 'password': 'senha1234', 'meta': {'pw_ok': True}}], 'admins': [], 'membros': [M],
           'config': [{'chave': 'login_banda', 'valor': True}], 'disponibilidade': [], 'pub': [{'id': k, 'j': v['j']} for k, v in PUB.items()]}
    c.add_init_script("try{if(!localStorage.getItem('__seeded')){localStorage.setItem('__seeded','1');localStorage.setItem('__stubdb',%s);localStorage.setItem('fv-band-auth',%s);localStorage.setItem('fv-me',%s);localStorage.setItem('rep.tour','1');localStorage.setItem('rep.meask','1');%s}}catch(e){}"
                      % (json.dumps(json.dumps(DBb)), json.dumps(json.dumps({'user': {'id': 'ub', 'email': 'banda@teste.local', 'user_metadata': {'pw_ok': True}}})), json.dumps(json.dumps(M)), extra))
    return c


import sys, time
ROLE = sys.argv[1]; VPS = [tuple(map(int, v.split('x'))) for v in sys.argv[2].split(',')]
JS_LIST = """()=>{const vis=e=>{const r=e.getBoundingClientRect();const cs=getComputedStyle(e);return r.width>2&&r.height>2&&cs.visibility!='hidden'&&cs.display!='none'&&cs.pointerEvents!='none'&&!e.disabled};
 const root=[...document.querySelectorAll('dialog[open]')].pop()||document.body;
 const L=[...root.querySelectorAll('button,a[href],summary,[onclick],[role=button],input[type=checkbox],input[type=radio],select,.it,.tab,.hb')].filter(vis);
 return L.map((e,i)=>{e.setAttribute('data-cw',i);const r=e.getBoundingClientRect();return {i,t:(e.innerText||e.getAttribute('aria-label')||e.title||e.id||e.className||'').toString().trim().replace(/\\s+/g,' ').slice(0,40),tag:e.tagName,w:Math.round(r.width),h:Math.round(r.height),x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}})}"""
JS_HIT = """([i])=>{const e=document.querySelector('[data-cw="'+i+'"]');if(!e)return 'gone';e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();const x=r.left+r.width/2,y=r.top+r.height/2;if(x<0||y<0||x>innerWidth||y>innerHeight)return 'off';const h=document.elementFromPoint(x,y);return (h&&(e===h||e.contains(h)||h.contains(e)))?'ok':'covered:'+(h?(h.tagName+'.'+(h.className||'').toString().slice(0,20)+'#'+h.id):'null')}"""
def run():
  with sync_playwright() as p:
    b = p.chromium.launch()
    for (w, h) in VPS:
        if ROLE == 'band':
            c = band_ctx(b); 
        else:
            lists = [{'id': k, 'j': v['j']} for k, v in PUB.items()]
            DB = {'users': [{'id': 'u1', 'email': 'adm@teste.local', 'password': 'senha123', 'meta': {'pw_ok': True}}], 'admins': [{'user_id': 'u1', 'email': 'adm@teste.local'}], 'membros': [], 'config': [], 'disponibilidade': [], 'team': [dict(x, u=1) for x in lists], 'pub': lists}
            c = ctx_of(b)
            c.route('**/vendor/supabase.min.js', lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB))
            c.route(lambda u: 'cdn.jsdelivr.net' in u and 'supabase' in u, lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB, headers={'access-control-allow-origin': '*'}))
            c.route('**/vendor/manifest.json', lambda r: r.fulfill(status=200, content_type='application/json', body='{}'))
            c.route('**/*.supabase.co/**', lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
            c.add_init_script("if(!localStorage.getItem('__seeded')){localStorage.setItem('__seeded','1');localStorage.setItem('__stubdb',%s);localStorage.setItem('adm:rep.tour','1')}" % json.dumps(json.dumps(DB)))
        c.add_init_script("window.open=()=>null;document.addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('a[href]');if(a&&!a.getAttribute('href').startsWith('#')){window.__nav=(window.__nav||[]).concat(a.getAttribute('href'));e.preventDefault()}},true)")
        pg = c.new_page(); pg.set_viewport_size({'width': w, 'height': h})
        ERR = []
        pg.on('pageerror', lambda x: ERR.append('PAGEERR ' + str(x)[:300]))
        pg.on('console', lambda m: ERR.append('CONSOLE ' + m.text[:250]) if m.type == 'error' and 'supabase' not in m.text.lower() and 'net::' not in m.text and 'Failed to load resource' not in m.text else None)
        pg.on('dialog', lambda d: d.dismiss())
        pg.goto(B + '/'); pg.wait_for_timeout(1500)
        if ROLE == 'adm':
            pg.fill('#fve', 'adm@teste.local'); pg.fill('#fvp', 'senha123'); pg.click('#fvf button[type=submit]'); pg.wait_for_timeout(9000)
        else:
            try: pg.wait_for_function('typeof S!="undefined"&&S.lists&&S.lists.length>0', timeout=20000)
            except Exception: pass
            pg.wait_for_timeout(1500)
        tabs = pg.evaluate("[...document.querySelectorAll('[data-t]')].map(e=>e.dataset.t).filter((v,i,a)=>a.indexOf(v)==i)")
        print(f'### {ROLE} {w}x{h} abas: {tabs}', flush=True)
        issues = []; nclick = 0
        for t in tabs:
            def reset():
                pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>{try{d.close()}catch(e){}});try{if(typeof fsExit=='function'&&document.body.classList.contains('fs'))fsExit()}catch(e){}")
                pg.evaluate(f"S.tab='{t}';R()"); pg.wait_for_timeout(150)
            reset()
            hov = pg.evaluate("document.documentElement.scrollWidth-innerWidth")
            if hov > 1: issues.append(f'[{t}] rolagem horizontal {hov}px')
            els = pg.evaluate(JS_LIST)
            seen = set()
            for e in els:
                key = (e['tag'], e['t'])
                if key in seen and e['tag'] in ('LI', 'DIV') : continue
                seen.add(key)
                reset(); els2 = pg.evaluate(JS_LIST)
                if e['i'] >= len(els2) or els2[e['i']]['t'] != e['t']:
                    m = [x for x in els2 if x['t'] == e['t'] and x['tag'] == e['tag']]
                    if not m: continue
                    e = m[0]
                hit = pg.evaluate(JS_HIT, [e['i']])
                if hit.startswith('covered'): issues.append(f'[{t}] botão coberto/inalcançável "{e["t"]}" ({e["w"]}x{e["h"]}) por {hit}')
                if e['w'] < 30 or e['h'] < 30:
                    if e['tag'] in ('BUTTON',) : issues.append(f'[{t}] alvo de toque pequeno "{e["t"]}" {e["w"]}x{e["h"]}') if w < 500 else None
                n0 = len(ERR)
                try:
                    pg.evaluate("i=>document.querySelector('[data-cw=\"'+i+'\"]').click()", e['i']); nclick += 1
                except Exception as ex:
                    issues.append(f'[{t}] clique falhou "{e["t"]}": {str(ex)[:100]}'); continue
                pg.wait_for_timeout(120)
                ov = pg.evaluate("document.documentElement.scrollWidth-innerWidth")
                if ov > 1: issues.append(f'[{t}] após clicar "{e["t"]}": rolagem horizontal {ov}px')
                if pg.evaluate("!!document.querySelector('dialog[open]')"):
                    sub = pg.evaluate(JS_LIST)
                    for s2 in sub[:25]:
                        n1 = len(ERR)
                        try: pg.evaluate("i=>{const e=document.querySelector('[data-cw=\"'+i+'\"]');e&&e.click()}", s2['i']); nclick += 1
                        except Exception: pass
                        pg.wait_for_timeout(80)
                        if len(ERR) > n1: issues.append(f'[{t}] > "{e["t"]}" > "{s2["t"]}": ' + ' | '.join(ERR[n1:n1+2]))
                        pg.evaluate("document.querySelectorAll('dialog[open]').length||0")
                        if not pg.evaluate("!!document.querySelector('dialog[open]')"):
                            # reabrir
                            pg.evaluate(f"S.tab='{t}';R()"); pg.evaluate("i=>{const e=document.querySelector('[data-cw=\"'+i+'\"]');}", e['i']); break
                if len(ERR) > n0: issues.append(f'[{t}] "{e["t"]}": ' + ' | '.join(ERR[n0:n0+2]))
        nav = pg.evaluate("window.__nav||[]")
        print(f'cliques: {nclick}; links externos clicados: {sorted(set(nav))[:30]}')
        seen=set()
        for i in issues:
            if i not in seen: print('  -', i); seen.add(i)
        print('erros únicos:', sorted(set(x[:160] for x in ERR))[:15])
        c.close()
    b.close()
run()
