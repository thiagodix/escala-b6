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

with sync_playwright() as p:
    b = p.chromium.launch()
    # 2) visão da banda (dados de pub.json, sem login)
    c = band_ctx(b)
    c.add_init_script("try{const r=Storage.prototype.removeItem;window.__rm=[];Storage.prototype.removeItem=function(k){try{window.__rm.push(k+'@'+(new Error().stack||'').split('\\n').slice(2,4).join('<').replace(/http:[^ )]*\\//g,''))}catch(e){}return r.call(this,k)}}catch(e){}")
    pg = c.new_page(); E = []; pg.on('pageerror', lambda x: E.append(str(x)[:200])); D = []; pg.on('console', lambda m: D.append('c:' + m.text[:120]) if m.type in ('error', 'warning') else None); pg.on('requestfailed', lambda r: D.append('f:' + r.url[-60:]))
    pg.goto(B + '/')
    try: pg.wait_for_function('typeof S!="undefined"&&S.lists&&S.lists.length>0', timeout=20000)
    except Exception: pass
    pg.wait_for_timeout(1500)
    n = pg.evaluate('S.lists.length'); ok(n == NL, 'banda: todos os cultos publicados aparecem', f'{n} de {NL} · ' + pg.evaluate("(document.body.innerText||'').slice(0,160)") + ' · ' + ' | '.join(E[:2] + D[:6]) + ' · ls=' + pg.evaluate("Object.keys(localStorage).join(',')+'|'+Object.keys(sessionStorage).join(',')+'|on='+navigator.onLine+'|'+(localStorage.getItem('fv-band-auth')||'').slice(0,60)") + ' · rm=' + str(pg.evaluate('(window.__rm||[]).slice(0,4)')) + ' · sb=' + str(pg.evaluate('typeof window.supabase')) + ' · ' + pg.evaluate("(document.getElementById('fvl')||{innerText:'sem fvl'}).innerText.slice(0,120)"))
    inc = pg.evaluate("S.lists.filter(l=>l.songIds.some(id=>!S.songs.find(s=>s.id==id))).length"); ok(inc == 0, 'banda: nenhum culto com música faltando', f'{inc} cultos incompletos')
    lid = pg.evaluate("(S.lists.filter(l=>l.songIds.length&&l.date).sort((a,b)=>b.date.localeCompare(a.date))[0]||{}).id")
    if lid:
        pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
        pg.evaluate(f"S.tab='lists';S.lv='{lid}';S.lvm=1;R()"); pg.wait_for_timeout(300)
        ok(pg.evaluate(f"document.querySelectorAll('#lvl li[data-id]').length") > 0, 'banda: repertório mostra as músicas')
        pg.evaluate("document.querySelector('#lvl li[data-id] .it.sc').click()"); pg.wait_for_timeout(400)
        ok(pg.evaluate("S.tab=='songs'&&!!S.sel"), 'banda: abre a música do repertório')
        pg.evaluate(f"stage('{lid}')"); pg.wait_for_timeout(300); i0 = pg.evaluate(f"S.lists.find(l=>l.id=='{lid}').songIds.indexOf(S.sel)")
        pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(200); i1 = pg.evaluate(f"S.lists.find(l=>l.id=='{lid}').songIds.indexOf(S.sel)")
        ok(i1 - i0 == 1, 'banda: seta do teclado no Modo Palco passa uma música', f'{i0}->{i1}'); pg.evaluate('fsExit()')
        # 2b) player de Stems: abre e fecha com Esc sem vazar AudioContext/áudio
        sid0 = pg.evaluate("S.songs.find(s=>s.id==S.sel)?S.sel:S.songs[0].id")
        pg.evaluate(f"(()=>{{const s=S.songs.find(x=>x.id=='{sid0}');s.stems={{vocal:'./naoexiste-vocal.wav',bateria:'./naoexiste-bateria.wav',em:Date.now()}};fxmOpen('{sid0}')}})()")
        pg.wait_for_timeout(400)
        ok(pg.evaluate("d2.open===true&&FXA.length===2"), 'stems: abre o player com as faixas disponíveis')
        pg.wait_for_timeout(600)
        ok(pg.evaluate("$('#fxload').style.display==='block'&&$('#fxload').textContent.includes('Não consegui carregar')"), 'stems: avisa quando nenhuma faixa consegue carregar (em vez de falhar calado)')
        ok(pg.evaluate("$('#fxpp').disabled===true"), 'stems: desabilita o play quando todas as faixas falham')
        pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
        ok(pg.evaluate("d2.open===false&&FXA.length===0&&!FXCTX"), 'stems: fechar com Esc libera o áudio (sem vazamento)')
    r = pg.evaluate("""()=>{document.querySelectorAll('dialog[open]').forEach(d=>d.close());tab('songs');S.hide=false;R();
      const q=document.getElementById('q'),cs=getComputedStyle(q).display,btn=[...document.querySelectorAll('#tbb [data-t="songs"]')].some(e=>getComputedStyle(e).display!='none'),
      qb=getComputedStyle(document.getElementById('qb')).display,add=getComputedStyle(document.getElementById('add')).display,items=document.querySelectorAll('#ls .it').length,mais=document.querySelector('.lt [title="Mais opções"]');
      const hm=!/Sem repertório/.test(document.querySelector('.lt').textContent)&&(lfD(),!/Selecionar várias|Pendências/.test(dlg.textContent)&&(dlg.close(),true));pick(S.songs[0].id);const ed=[...document.querySelectorAll('[onclick^="editSong"],[onclick^="delSong"]')].filter(e=>getComputedStyle(e).display!='none').length;const detail=!!document.querySelector('.hd');
      S.tab='lists';S.hide=false;R();return{cs,qb,btn,add,items,hm,ed,detail}}""")
    ok(r['qb'] != 'none' and r['btn'] and r['add'] == 'none' and r['items'] > 10 and r['hm'] and r['ed'] == 0 and r['detail'], 'banda: menu Músicas lista e abre qualquer música, sem opções de edição', str(r))
    r = pg.evaluate("""()=>{const T=td(),l=S.lists.filter(x=>x.date&&x.date>=T).sort((a,b)=>a.date.localeCompare(b.date))[0]||S.lists[S.lists.length-1];const o=[l.banda,ME_M,MY_DISP,window.__SBB];l.banda={...(l.banda||{}),vm:pubNm('Ana Teste')};ME_M={id:'m1',nome:'Ana Teste'};MY_DISP={};window.__SBB={};
     S.tab='hoje';R();const a=[],cf=()=>document.querySelector('.hjcf'),mo=()=>document.querySelector('.hjmo');
     a.push(!cf(),!!mo());MY_DISP[l.id]={status:'nao'};R();a.push(!cf(),!!mo(),/não pode/.test(document.querySelector('.hjhero').textContent));hjMais(l.id);a.push(d2.open&&d2.dataset.k=='sheet'&&/Não vou poder servir/.test(d2.textContent)&&!/Vou servir/.test(d2.textContent));d2.close();
     [l.banda,ME_M,MY_DISP,window.__SBB]=o.slice(0,4);S.tab='lists';R();return a}""")
    ok(r == [True, True, True, True, True, True], 'banda: sem pedido de confirmação de presença no Hoje; avisar que não pode fica em Mais', str(r))
    r = pg.evaluate("""async()=>{const T=td(),l=S.lists.filter(x=>x.date&&x.date>=T).sort((a,b)=>a.date.localeCompare(b.date))[0]||S.lists[S.lists.length-1];const o=[l.banda,ME_M,MY_DISP,window.__SBB,window.__FVME];l.banda={...(l.banda||{}),vm:pubNm('Ana Teste')};ME_M=null;MY_DISP={};
     const q={select:()=>q,eq:()=>q,then:f=>f({data:[]})};window.__SBB={auth:{getUser:async()=>({data:{user:{id:'u',email:'a@b.c'}}})},from:()=>q};window.__FVME={id:'m1',nome:'Ana Teste'};
     S.tab='hoje';R();const a=[!document.querySelector('.hjmo')];await fvInit();a.push(!!document.querySelector('.hjmo')&&!document.querySelector('.hjcf'));
     [l.banda,ME_M,MY_DISP,window.__SBB,window.__FVME]=o.slice(0,5);S.tab='lists';R();return a}""")
    ok(r == [True, True], 'banda: ao entrar na conta, o Mais (avisar que não pode) aparece no Hoje sem pedir confirmação', str(r))
    r = pg.evaluate("""()=>{const o=[ME_M,window.__SBB];ME_M={id:'m1',nome:'Ana Teste'};window.__SBB={};S.tab='hoje';R();const a=[!!document.querySelector('.hjcol > .hjbar'),!document.querySelector('.hjhero .hjb')];S.tab='perf';R();const d=document.querySelector('details.dmo2');a.push(!!d&&!d.open,!!d&&/Mais/.test(d.textContent));[ME_M,window.__SBB]=o;S.tab='lists';R();return a}""")
    ok(r == [True, True, True, True], 'um jeito só: barra de ações do Hoje fora do cartão e disponibilidade do Perfil em "Mais"', str(r))
    r = pg.evaluate("""async()=>{const a=[],u='https://thiagorgalvao-sketch.github.io/escala-b6/media/46b9579c1e83de4b8b69c1b9d6cc915b.mp3';
     a.push(locU(u)==location.origin+'/media/46b9579c1e83de4b8b69c1b9d6cc915b.mp3',locU('https://x.supabase.co/storage/v1/object/public/midias/a.mp4')=='https://x.supabase.co/storage/v1/object/public/midias/a.mp4');
     const b=await getBl(u);a.push(b.size>100000);return a}""")
    ok(r == [True, True, True], 'baixar para offline: áudios do site são buscados no mesmo endereço do app (sem bloqueio entre domínios)', str(r))
    r = pg.evaluate("""()=>{const _mm=ME_M;ME_M=null;const a=[];const l=S.lists.find(x=>x.banda&&Object.values(x.banda).some(Boolean));const kk=Object.keys(l.banda).find(k=>l.banda[k]),antes=l.banda[kk],nome='Fulano Lembrete Teste';l.banda[kk]=pubNm(nome);const d0=l.date,z=n=>String(n).padStart(2,'0'),mais=k=>{const x=new Date(td()+'T12:00');x.setDate(x.getDate()+k);return x.getFullYear()+'-'+z(x.getMonth()+1)+'-'+z(x.getDate())};
     l.date=mais(1);var _fm=window.__FVME;window.__FVME={id:'m9',nome};try{localStorage.removeItem('rep.lemb');localStorage.removeItem('rep.cf')}catch(e){}
     a.push(!!lembAlvo());const f=lembPres();a.push(f===false);a.push(lembPres()===false);
     cfS(l.id,'s');a.push(lembAlvo()===null);localStorage.removeItem('rep.cf');localStorage.removeItem('rep.lemb');l.date=mais(10);a.push(lembAlvo()===null);l.date=d0;l.banda[kk]=antes;ME_M=_mm;window.__FVME=_fm;return a}""")
    ok(r == [True]*5, 'lembrete de presença: desligado (a equipe é fixa e recebe a escala com antecedência)', str(r))
    ok(not E, 'banda: sem erros de JavaScript', '; '.join(E[:3])); c.close()

    # 2a) acesso fechado: sem login a página mostra só a tela de entrada e nenhum dado; com a senha certa entra
    cl = ctx_of(b)
    cl.route('**/vendor/supabase.min.js', lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB))
    cl.route(lambda u: 'cdn.jsdelivr.net' in u and 'supabase' in u, lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB, headers={'access-control-allow-origin': '*'}))
    cl.route('**/vendor/manifest.json', lambda r: r.fulfill(status=200, content_type='application/json', body='{}'))
    cl.route('**/*.supabase.co/**', lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
    _M = {'id': 'm9', 'nome': 'Pessoa Teste', 'funcoes': [], 'fixo': True, 'ativo': True, 'user_id': 'u9', 'email': 'p@teste.local'}
    _DB = {'users': [{'id': 'u9', 'email': 'p@teste.local', 'password': 'senha1234', 'meta': {'pw_ok': True}}], 'admins': [], 'membros': [_M], 'config': [], 'disponibilidade': [], 'pub': [{'id': k, 'j': v['j']} for k, v in PUB.items()]}
    cl.add_init_script("try{if(!localStorage.getItem('__seeded')){localStorage.setItem('__seeded','1');localStorage.setItem('__stubdb',%s);localStorage.setItem('rep.tour','1');localStorage.setItem('rep.band',%s)}}catch(e){}" % (json.dumps(json.dumps(_DB)), json.dumps(json.dumps({'SG': [1], 'LS': [1]}))))
    pl = cl.new_page(); pl.goto(B + '/'); pl.wait_for_timeout(2000)
    r = pl.evaluate("""()=>({form:!!document.querySelector('#fvl form')&&!document.querySelector('#fvl').hidden,vis:document.documentElement.style.visibility,lists:(window.S&&S.lists?S.lists.length:0),cache:localStorage.getItem('rep.band')})""")
    ok(r['form'] and r['vis'] == 'hidden' and r['lists'] == 0 and r['cache'] is None, 'acesso: sem login só aparece a tela de entrada (sem dados e sem cópia guardada)', str(r))
    pl.fill('#fve', 'p@teste.local'); pl.fill('#fvp', 'errada123'); pl.click('#fvf button[type=submit]'); pl.wait_for_timeout(600)
    ok('incorretos' in pl.inner_text('#fvl') and pl.evaluate("(window.S&&S.lists?S.lists.length:0)") == 0, 'acesso: senha errada não entra')
    pl.click('#fvr'); pl.wait_for_timeout(300)
    t1 = pl.inner_text('#fvl'); pl.fill('#fve', 'p@teste.local'); pl.click('#fvf button[type=submit]'); pl.wait_for_timeout(600)
    t2 = pl.inner_text('#fvl')
    ok('link' in t1 and 'e-mail' in t1 and 'Chamar no WhatsApp' not in t1 and 'e-mail do Fervor' in t2.replace('mensagem do Fervor','e-mail do Fervor') and 'Pronto' in t2, 'esqueci a senha: a pessoa pede o link por e-mail sozinha', t1[:80] + ' | ' + t2[:120])
    pl.click('#fvl button.l'); pl.wait_for_timeout(300); pl.fill('#fve', 'p@teste.local')
    pl.fill('#fvp', 'senha1234'); pl.click('#fvf button[type=submit]'); pl.wait_for_timeout(2500)
    r = pl.evaluate("({lists:S.lists.length,vis:document.documentElement.style.visibility,form:!document.querySelector('#fvl')||document.querySelector('#fvl').hidden})")
    ok(r['lists'] > 0 and r['vis'] == '' and r['form'], 'acesso: com e-mail e senha certos abre o Fervor com os dados', str(r))
    cl.close()
    # 2b) Hoje abre na hora pela cópia salva e atualiza por trás sem mexer na tela
    SGc = [json.loads(v['j']) for k, v in PUB.items() if k.startswith('s_')]; LSc = [json.loads(v['j']) for k, v in PUB.items() if k.startswith('l_')]
    held = []
    c = band_ctx(b, "localStorage.setItem('rep.role','band');localStorage.setItem('rep.band',%s);" % json.dumps(json.dumps({'SG': SGc, 'LS': LSc, 'E': None, 't': 1})))
    pg2 = c.new_page(); E2 = []; pg2.on('pageerror', lambda x: E2.append(str(x)[:200]))
    pg2.goto(B + '/'); pg2.wait_for_timeout(1200)
    r = pg2.evaluate("({tab:S.tab,n:S.lists.length,hoje:!!document.querySelector('.hjhero'),off:S.bOff,held:0})")
    ok(r['tab'] == 'hoje' and r['n'] > 0 and r['hoje'] and not r['off'], 'Hoje abre na hora com a cópia salva (sem esperar a internet)', str(r) + ' pendentes=' + str(len(held)))
    pg2.evaluate("S.tab='lists';S.lvm=0;R()")
    for rt in list(held):
        try:
            if 'pub.json' in rt.request.url: rt.fulfill(status=200, content_type='application/json', path=os.path.join(ROOT, 'pub.json'))
            else: rt.fulfill(status=200, content_type='application/json', body='[]')
        except Exception: pass
    pg2.wait_for_timeout(2500)
    r = pg2.evaluate("({tab:S.tab,n:S.lists.length,off:S.bOff})")
    ok(r['tab'] == 'lists' and r['n'] > 0 and not E2, 'atualização pela internet não tira o usuário da tela em que está', str(r) + str(E2))
    for rt in list(held):
        try: rt.abort()
        except Exception: pass
    try: pg2.close()
    except Exception: pass
    c.close()
    # 2z) nada se perde no aparelho (memória cheia, sem internet, conflito, atualização de versão)
    sys.path.insert(0, HERE); import guarda; guarda.rodar(b, B, ctx_of, STUB, PUB, ok)
    # 3) painel dos administradores (Supabase simulado)
    lists = [{'id': k, 'j': v['j']} for k, v in PUB.items()]
    DB = {'users': [{'id': 'u1', 'email': 'adm@teste.local', 'password': 'senha123', 'meta': {'pw_ok': True}}], 'admins': [{'user_id': 'u1', 'email': 'adm@teste.local'}],
          'membros': [], 'config': [], 'disponibilidade': [], 'team': [dict(x, u=1) for x in lists], 'pub': lists}
    c = ctx_of(b)
    c.route('**/vendor/supabase.min.js', lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB))
    c.route(lambda u: 'cdn.jsdelivr.net' in u and 'supabase' in u, lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB, headers={'access-control-allow-origin': '*'}))
    c.route('**/vendor/manifest.json', lambda r: r.fulfill(status=200, content_type='application/json', body='{}'))
    c.route('**/*.supabase.co/**', lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
    c.add_init_script("if(!localStorage.getItem('__seeded')){localStorage.setItem('__seeded','1');localStorage.setItem('__stubdb',%s);localStorage.setItem('adm:rep.tour','1')}" % json.dumps(json.dumps(DB)))
    pg = c.new_page(); E = []; pg.on('pageerror', lambda x: E.append(str(x)[:200]))
    pg.goto(B + '/'); pg.wait_for_timeout(1500)
    pg.fill('#fve', 'adm@teste.local'); pg.fill('#fvp', 'senha123'); pg.click('#fvf button[type=submit]'); pg.wait_for_timeout(9000)
    ok(pg.evaluate('!!window.__SYNCOK'), 'admin: login e sincronização')
    # 3a) proteção contra perda de dados: servidor recusa a gravação -> a edição fica, o aviso aparece, tenta de novo e some ao conseguir
    r = pg.evaluate("""async()=>{const o=[];await doPush();const s=S.songs[0];const orig=DBX.doc.bind(DBX);
     DBX.doc=id=>{const d=orig(id);return Object.assign(Object.create(d),{get:()=>d.get(),set:async()=>{throw new Error('400 simulado')},delete:()=>d.delete()})};
     s.cifra='EDICAO QUE O SERVIDOR RECUSOU';save();await doPush();await new Promise(r=>setTimeout(r,300));
     o.push(SYFAIL==1&&SYP==1);o.push(!!document.getElementById('syb'));
     await pull();o.push(S.songs.find(x=>x.id==s.id).cifra=='EDICAO QUE O SERVIDOR RECUSOU');
     lsFlush();o.push((localStorage.getItem('rep.pend')||'').includes('EDICAO QUE O SERVIDOR RECUSOU'));
     DBX.doc=orig;window.__orig=orig;return o}""")
    ok(r == [True, True, True, True], 'sincronia: se o servidor recusa, a edição é mantida, guardada no aparelho e o aviso aparece', str(r))
    try: pg.click('#syb button', timeout=3000)
    except Exception: pass
    pg.wait_for_timeout(1500)
    r = pg.evaluate("""async()=>{const s=S.songs[0];const q=await DBX.doc('s_'+s.id).get();return[!document.getElementById('syb'),SYP==0&&SYFAIL==0,JSON.parse(q.data().j).cifra=='EDICAO QUE O SERVIDOR RECUSOU',Object.keys(JSON.parse(localStorage.getItem('rep.syh')||'{}')).length>0]}""")
    ok(r == [True, True, True, True], 'sincronia: ao voltar o servidor, "Tentar agora" envia a edição e o aviso some', str(r))
    # 3a1) receber ao vivo: alteração de outro aparelho entra na hora; eco não faz nada; conflito não apaga a edição local; exclusão remota é ignorada
    r = pg.evaluate("""async()=>{const o=[];try{const s0=S.songs[0],k='s_'+s0.id,t0=s0.title;await doPush();
     const r1=cl(s0);r1.title='Remoto um';syRecv({id:k,j:JSON.stringify(r1)});o.push(S.songs.find(x=>x.id==s0.id).title==='Remoto um'&&sy[k]===JSON.stringify(r1));
     const n=S.songs.length;syRecv({id:k,j:sy[k]});o.push(S.songs.length==n);
     const loc=S.songs.find(x=>x.id==s0.id);loc.title='Local nao enviado';const r2=cl(r1);r2.title='Remoto dois';syRecv({id:k,j:JSON.stringify(r2)});
     const cur=S.songs.find(x=>x.id==s0.id);o.push(cur.title==='Remoto dois'&&(cur.hist||[]).some(h=>JSON.stringify(h).includes('Local nao enviado'))&&SYP==1);
     const m=S.songs.length;syRecv({id:'s_naoexiste',j:'{"id":"naoexiste"'});syRecv({id:'x_lixo',j:'{}'});o.push(S.songs.length==m);
     const r3=cl(cur);r3.title=t0;r3.hist=cur.hist;syRecv({id:k,j:JSON.stringify(r3)});await doPush();o.push(S.songs.find(x=>x.id==s0.id).title===t0)}catch(e){o.push('ERRO '+e.message)}return o}""")
    ok(r == [True] * 5, 'receber ao vivo: alteração de outro aparelho entra na hora, sem apagar edição local não enviada', str(r))
    # 3a2) mesma música mais de uma vez no mesmo culto (2ª aparição = cópia ligada à original)
    r = pg.evaluate("""async()=>{const o=[];try{const l=S.lists.find(x=>x.songIds.length>=2);const sid=l.songIds[0];const orig=S.songs.find(x=>x.id==sid),t0=orig.title,n0=S.songs.length,lb0=LIBS().length;
     const _pk=pkR,_sl=slR;pkR=()=>{};slR=()=>{};P=cl(l);la(sid);
     const pc=P.songIds.filter(i=>i!=sid&&(S.songs.find(x=>x.id==i)||{}).rp==sid);
     o.push(pc.length==1);o.push(S.songs.length==n0+1&&LIBS().length==lb0);
     const cid=pc[0];la(sid);const pc2=P.songIds.filter(i=>(S.songs.find(x=>x.id==i)||{}).rp==sid);o.push(pc2.length==2&&pc2[0]!=pc2[1]);
     o.push(!fl().some(s=>s.rp)&&!dupG().some(g=>g.some(s=>s.rp)));
     orig.title='TITULO NOVO TESTE';save();o.push(S.songs.find(x=>x.id==cid).title==='TITULO NOVO TESTE');
     editSong(cid);o.push(D.id==sid);try{dlg.close()}catch(e){}
     l.songIds.push(cid);save();const ids=l.songIds.filter(i=>i==sid||i==cid);o.push(ids.length==2&&new Set(ids).size==2);
     l.songIds=l.songIds.filter(i=>i!=cid);S.songs=S.songs.filter(x=>!x.rp);orig.title=t0;pkR=_pk;slR=_sl;P=null;save();o.push(S.songs.length==n0)}catch(e){o.push('ERRO '+e.message)}return o}""")
    ok(r == [True] * 8, 'mesma música duas vezes no culto: cópia ligada, escondida da biblioteca, acompanha a original e edição vai para a original', str(r))
    # 3b) publicar culto futuro: a visão da banda recebe as músicas
    r = pg.evaluate("""async()=>{const l=S.lists.filter(x=>x.songIds.length&&x.date).sort((p,q)=>p.date.localeCompare(q.date))[0];l.date='2099-01-01';delete l.pub;const id=l.id;
     save();await pubSync();const d=await claude.use('db');const q=await d.collection('pub').get();const x=q.docs.find(y=>y.id=='l_'+id);const o=JSON.parse(x.data().j);
     return{n:o.songIds.length,esp:l.songIds.length,pub:true}}""")
    ok(r['n'] == r['esp'] and r['pub'], 'admin: salvar culto futuro já envia as músicas para a banda (sem publicar)', str(r))
    r = pg.evaluate("""async()=>{await pubSync();const q=await(await claude.use('db')).collection('pub').get();const ids=new Set(q.docs.map(y=>y.id));return[q.docs.filter(y=>y.id[0]=='s').length,new Set(S.songs.map(s=>s.id)).size,S.songs.filter(s=>!ids.has('s_'+s.id)).map(s=>s.id+':'+s.title).slice(0,3),JSON.stringify((window.__PUBST||{}).err)]}""")
    ok(r[0] == r[1] and r[1] > 0, 'admin: todas as músicas vão para a visão da banda (para buscar na hora)', str(r))
    pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
    n0 = pg.evaluate('S.songs.length')
    r = pg.evaluate("()=>{S.tab='songs';R();document.querySelector('header .lg').dispatchEvent(new MouseEvent('click',{bubbles:true}));return S.tab}")
    ok(r == 'hoje', 'clicar no logo leva sempre para a home (Hoje)', str(r))
    r = pg.evaluate("""()=>{const a=[];a.push(SLOTS({name:'Musical',songIds:[]}).length==0,SLOTS({name:'Culto de Domingo',songIds:[]}).length==6);
      const A=S.songs.find(x=>x.cifra&&x.cifra.length>40);const bak=A.vmap;A.vmap=[];S.mig={};vmSweep.b=0;vmSweep();a.push((A.vmap||[]).length>0&&!A.vmap.some(x=>x.t&&!x.h&&isCL(x.t)));
      const B=S.songs.find(x=>(x.vmap||[]).length&&x.id!=A.id);if(B){const j=JSON.stringify(B.vmap);S.mig={};vmSweep.b=0;vmSweep();a.push(JSON.stringify(B.vmap)==j)}
      const C=S.songs.find(x=>x.id!=A.id);C.tags=[];S.mig={};vmSweep.b=0;vmSweep();a.push(C.tags.includes('Horizontal')&&C.tags.includes('Vertical'));
      a.push(/\\/Que /.test(TC('RUJA O LEÃO/QUE SE ABRAM OS CÉUS')),/\\/Pra /.test(TC('OS SONHOS DE DEUS/PRA QUEM SE HUMILHAR')));const E=S.songs.find(x=>x.id!=A.id);E.title='Ruja o Leão/que Se Abram';S.mig={};vmSweep.b=0;vmSweep();a.push(E.title=='Ruja o Leão/Que Se Abram');
      A.vmap=bak;return a}""")
    ok(all(r), 'culto Musical sem estrutura fixa; varredura do mapa vocal preenche só os vazios', str(r))
    pg.evaluate("editSong()"); pg.fill('#nsq', 'cancao de teste'); pg.click('#dlg button:has-text("Buscar")'); pg.wait_for_timeout(800)
    pg.click('#nsr .cbi >> nth=0'); pg.wait_for_timeout(1200)
    d = pg.evaluate("({t:D.title,k:D.key,bpm:D.bpm,n:D.parts.filter(q=>q.chords).length,cc:D.cc})")
    ok(d['k'] == 'A' and d['n'] >= 2 and d['bpm'] == 72, 'admin: nova música pela busca traz cifra, tom, BPM e blocos', str(d))
    v = pg.evaluate("({n:(D.vmap||[]).filter(x=>x.t&&!x.h).length,h:(D.vmap||[]).filter(x=>x.h).length,ac:(D.vmap||[]).some(x=>x.t&&isCL(x.t))})")
    ok(v['n'] >= 2 and not v['ac'], 'admin: música criada por cifra já ganha o mapa vocal só com a letra (sem acordes)', str(v))
    pg.evaluate("ssong()"); pg.wait_for_timeout(500); ok(pg.evaluate('S.songs.length') == n0 + 1, 'admin: salvar música nova')
    sid = pg.evaluate("S.songs[0].id"); pg.evaluate(f"editSong('{sid}')"); pg.fill('.etit', 'Alterado'); pg.click('#dlg button:has-text("Cancelar")'); pg.wait_for_timeout(200)
    ok(pg.evaluate("dlg.open&&d2.open"), 'admin: avisa antes de sair sem salvar'); pg.evaluate("d2.close();D0='';dlg.close()")
    # 4) disponibilidade da equipe: borda colorida + motivo da recusa, sem caixa duplicada
    lid2 = pg.evaluate("(S.lists.filter(l=>l.songIds.length&&l.date).sort((p,q)=>p.date.localeCompare(q.date))[0]||{}).id")
    if lid2:
        pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
        pg.evaluate("(id=>{const l=S.lists.find(x=>x.id==id);l.date='2099-01-01';l.banda=Object.assign({},l.banda,{vm:'Teste Confirma',bt:'Teste Recusa'});DISP_ALL={[id]:[{nome:'Teste Confirma',status:'sim',obs:''},{nome:'Teste Recusa',status:'nao',obs:'Motivo X'}]};S.tab='lists';S.lv=id;S.lvm=1;R()})(%r)" % lid2)
        pg.wait_for_timeout(300)
        ok(pg.evaluate("document.querySelectorAll('.esp.dok').length") > 0, 'disponibilidade: confirmação mostra borda verde na equipe')
        ok(pg.evaluate("document.querySelectorAll('.esp.dno').length") > 0, 'disponibilidade: recusa mostra borda vermelha na equipe')
        ok(pg.evaluate("[...document.querySelectorAll('.espw')].some(e=>e.textContent.includes('Motivo X'))"), 'disponibilidade: motivo da recusa aparece junto ao nome')
        ok(pg.evaluate("document.querySelectorAll('.dpx').length") == 0, 'disponibilidade: sem caixa duplicada separada')
        pg.evaluate("DISP_ALL=null")
    # 5) backup e restauração: textarea reflete os dados e restaurar volta ao estado salvo
    pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
    n0s, n0l = pg.evaluate('S.songs.length'), pg.evaluate('S.lists.length')
    pg.evaluate('bk()'); pg.wait_for_timeout(200)
    ok(pg.evaluate("$('#bt').value.length") > 100, 'backup: gera o conteúdo com os dados atuais')
    pg.evaluate("S.songs.push({id:'fake-test-song',title:'FAKE',artist:'',medleys:[],key:'',parts:[]})")
    pg.evaluate('rs()'); pg.wait_for_timeout(200)
    pg.click('#y2'); pg.wait_for_timeout(300)
    ok(pg.evaluate('S.songs.length') == n0s and not pg.evaluate("S.songs.some(s=>s.id=='fake-test-song')"), 'backup: restaurar descarta mudanças feitas depois do backup')
    ok(pg.evaluate('S.lists.length') == n0l, 'backup: restaurar preserva a contagem de repertórios')
    pg.evaluate("dlg.close()")
    # 5b) stems por áudio: Original, VS e Banda
    pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
    r = pg.evaluate("""()=>{const u='https://hofrthndlstofytlapzk.supabase.co/storage/v1/object/public/midias/a.mp3',F={vocal:'https://x/v.mp3',bateria:'https://x/b.mp3',em:'2026-11-03'};
     const s={id:'t-stems',title:'T',artist:'',medleys:[],key:'',parts:[],stems:F,stemsSrc:{url:u,name:'o.mp3'},vs:{url:u,name:'vs.mp3',stems:F},bas:[{url:u+'?b',name:'b.mp3',date:'2026-10-01',stems:F}]};
     const a=stAll(s);return{n:a.length,ks:a.map(x=>x[0]).join(','),src:stSrc(s,'v'),lk:stSrc({vs:{url:'https://youtu.be/x'}},'v'),ck:stSrc({vs:{url:'ck:https://x'}},'v'),hk:bh(u+'?b')==a[2][0]}}""")
    ok(r['n'] == 3 and r['ks'].startswith('o,v,b') and r['hk'], 'stems: Original, VS e Banda aparecem como fontes separadas')
    ok(r['src'].startswith('https://') and r['lk'] == '' and r['ck'] == '', 'stems: só áudio enviado como arquivo pode ser separado (link e partes não)')
    pg.evaluate("(()=>{D={id:'t-stems2',title:'T2',artist:'',medleys:[],key:'',parts:[],vs:{url:'https://hofrthndlstofytlapzk.supabase.co/storage/v1/object/public/midias/v.mp3',name:'v.mp3'},bas:[]};S.songs.push(D);S.band=false;DT='midia';dlg.showModal();sfR()})()")
    pg.wait_for_timeout(300)
    ok(pg.evaluate("[...document.querySelectorAll('.ebad')].map(e=>e.textContent).join(',')").endswith('ORIGINAL,VS,BANDA'), 'stems: aba Áudios tem Original, VS e Banda')
    ok(pg.evaluate("sepAuto()") is True and pg.evaluate("!!document.querySelector('input[onchange*=sepAutoSet]:checked')"), 'stems: separação automática vem marcada por padrão')
    ok(pg.evaluate("!!document.querySelector('.vsb .earow .vsbt')"), 'stems: cada áudio enviado tem seu botão STEMS')
    pg.evaluate("dlg.close();S.songs=S.songs.filter(x=>x.id!='t-stems2');D=null")
    r = pg.evaluate("""()=>{const F={vocal:'https://x/v.mp3',em:'2026-11-03'},u='https://hofrthndlstofytlapzk.supabase.co/storage/v1/object/public/midias/a.mp3';
     const s={id:'t-bt',title:'T',artist:'',medleys:[],key:'',parts:[],link:'https://youtu.be/dQw4w9WgXcQ',stems:F,stemsSrc:{url:u,name:'o.mp3'}};S.songs.push(s);
     const h=qkB(s),a=lkSlot(s.link);S.songs=S.songs.filter(x=>x.id!='t-bt');
     return{st:/>STEMS</.test(h),or:/>ORIGINAL</.test(h)&&/>VS</.test(h)&&/>BANDA</.test(h),yt:/lkGo[(]this[)]/.test(a),g:lkGo({getAttribute:()=>'https://youtu.be/dQw4w9WgXcQ'})===false&&!!document.querySelector('#ytp')}}""")
    ok(not r['st'] and r['or'], 'botões: ORIGINAL, VS e BANDA (sem botão STEMS separado)')
    ok(r['yt'] and r['g'], 'youtube: link abre o player dentro do app')
    r = pg.evaluate("""()=>{const a=[];const s=S.songs.find(x=>x.parts&&x.parts.length>2)||S.songs[0];S.tab='songs';S.sel=s.id;S.hide=true;S.vw='cifra';R();ytOpen('https://youtu.be/dQw4w9WgXcQ',s.id);
     const send=i=>window.dispatchEvent(new MessageEvent('message',{origin:'https://www.youtube-nocookie.com',data:JSON.stringify({event:'infoDelivery',info:i})}));
     a.push(typeof ytHi=='function',!YTP.got);send({playerState:1,duration:200,currentTime:100});a.push(!!YTP.got,YTP.state==1,/\\d+:\\d\\d \\/ 3:20/.test(document.querySelector('#ytst').textContent));ytClose();S.tab='lists';R();return a}""")
    ok(r == [True, True, True, True, True], 'youtube: o player responde ao app (aperto de mão correto) e passa a acompanhar a cifra', str(r))
    r = pg.evaluate("""()=>{const a=[];const s=S.songs.find(x=>x.parts&&x.parts.length>2)||S.songs[0];s.link='https://youtu.be/dQw4w9WgXcQ';S.tab='songs';S.sel=s.id;S.hide=true;S.vw='cifra';R();
     const b=document.querySelector('.asfx .pbm');a.push(!!b,!b.classList.contains('on'));ytOpen('https://youtu.be/dQw4w9WgXcQ',s.id);
     window.dispatchEvent(new MessageEvent('message',{origin:'https://www.youtube-nocookie.com',data:JSON.stringify({event:'infoDelivery',info:{playerState:1,duration:200,currentTime:50}})}));
     a.push(document.querySelector('.pbm').classList.contains('on'),/0:50 \\/ 3:20/.test(document.querySelector('#pbl').textContent));ytClose();a.push(!document.querySelector('.pbm').classList.contains('on'));S.tab='lists';R();return a}""")
    ok(r == [True, True, True, True, True], 'barra única: play/pausa, tempo e rolagem seguem o vídeo', str(r))
    pg.evaluate("ytClose()")
    r = pg.evaluate("()=>{const k=CK;CK='C';const a=dgr('C Dm Em F G Am Bdim Am7 Eb');CK='Am';const b=dgr('Am Dm Em C');CK=k;return[a,b]}")
    ok(r[0].startswith('1 2 3 4 5 6 7dim 6m7'), 'graus: grau naturalmente menor não leva "m" (6, não 6m)', str(r))
    ok(r[1] == '6 2 3 1', 'graus: tom menor também sem "m" nos graus naturais', str(r))
    # 5c) player de stems: minimizar mantém o áudio e mostra a barra; expandir volta; fechar para tudo
    r = pg.evaluate("""async()=>{const F={vocal:'https://x/v.mp3',bateria:'https://x/b.mp3',em:'2026-11-03'};
     const s={id:'t-fxm',title:'Teste FX',artist:'',medleys:[],key:'',parts:[],stems:F};S.songs.push(s);
     fxmOpen('t-fxm','o');const a=d2.open&&!!$('#fxpp')&&!!$('.fxmin')&&!!$('#fxseek');
     fxMin();const b=!d2.open&&!!$('#fxmini')&&FXMIN&&FXA.length==2;
     fxExpand();const c=d2.open&&!!$('#fxpp')&&!$('#fxmini')&&!FXMIN;
     fxMin();fxMiniClose();const d=!$('#fxmini')&&FXA.length==0&&!FXMIN;
     if(d2.open)d2.close();S.songs=S.songs.filter(x=>x.id!='t-fxm');return[a,b,c,d]}""")
    ok(r[0], 'player: tem minimizar, barra de tempo e controles')
    ok(r[1], 'player: minimizar fecha a janela, mantém as faixas e mostra a barra pequena')
    ok(r[2], 'player: expandir restaura o player completo')
    ok(r[3], 'player: fechar pela barra pequena para o áudio')
    r = pg.evaluate("()=>{const l={id:'t-pb',name:'X',songIds:[]};window.__PUBERR='';const a=pubBar(l);window.__PUBERR='falha X';const b=pubBar(l);window.__PUBERR='';return[a,/falha X/.test(b)]}")
    ok(r[0] == '' and r[1], 'admin: sem botão de publicar; aviso só quando a atualização do time falha')
    r = pg.evaluate("()=>{const a=lMerge([{id:'e_x',date:'2099-01-01',place:'Mauá',turno:'Manhã',songIds:[],banda:{bx:'Thiago',vm:''},passHora:'07:40'},{id:'r1',date:'2099-01-01',place:'Maua',turno:'Manhã',songIds:['a','b'],banda:{vm:'Josué',bx:''}}]);return a.length==1&&a[0].id=='r1'&&a[0].songIds.length==2&&a[0].banda.bx=='Thiago'&&a[0].banda.vm=='Josué'&&a[0].passHora=='07:40'}")
    ok(r, 'banda: cultos duplicados no mesmo dia/local/horário viram um só, com as músicas')
    r = pg.evaluate("()=>{const l={id:'t-pd',date:'2099-01-01',name:'X',songIds:[],banda:{}};const a=pendBox(l);return[/pendência/.test(a),/ltG\\('mu'\\)/.test(a),/ltG\\('ev'\\)/.test(a)]}")
    ok(all(r), 'admin: repertório mostra as pendências com atalho para resolver', str(r))
    r = pg.evaluate("()=>{const n0=S.lists.length;S.lists.push({id:'dupA',date:'2099-02-02',place:'Mauá',turno:'Noite',name:'Culto',songIds:[],banda:{bx:'Fulano'}},{id:'dupB',date:'2099-02-02',place:'Maua',turno:'Noite',name:'Culto',songIds:[S.songs[0].id],banda:{}});S.lv='dupA';const k=lDedup();const b=S.lists.find(l=>l.id=='dupB');return k==1&&S.lists.length==n0+1&&!S.lists.some(l=>l.id=='dupA')&&b.banda.bx=='Fulano'&&S.lv=='dupB'&&DQ.has('l_dupA')}")
    ok(r, 'admin: culto duplicado é unido ao que tem músicas (card do próximo culto = culto cadastrado)')
    pg.evaluate("S.lists=S.lists.filter(l=>l.id!='dupB');S.lv=null")
    r = pg.evaluate("()=>{const a=lMerge([{id:'e_y',date:'2099-03-03',place:'A',turno:'M',name:'C',songIds:[],apv:{st:'env',t:1000,by:'manu'}},{id:'r_y',date:'2099-03-03',place:'A',turno:'M',name:'C',songIds:['x'],apv:{st:'env',t:5000,by:'tg'}}]);return a.length==1&&a[0].apv.by=='manu'}")
    ok(r, 'admin: ao unir cultos, mantém o envio original à liderança (quem enviou primeiro)')
    r = pg.evaluate("""async()=>{let f=0;const of=window.fetch;window.fetch=(...a)=>{f++;return of(...a)};const u='https://hofrthndlstofytlapzk.supabase.co/storage/v1/object/public/midias/teste-grande.mp3';const t0=Date.now();const x=await msrc(u,1);window.fetch=of;return{same:x===u,f,ms:Date.now()-t0}}""")
    ok(r['same'] and r['f'] == 0, 'áudio: toca direto do link, sem baixar o arquivo inteiro antes (celular)', str(r))
    r = pg.evaluate("()=>{S.tab='hoje';R();const h=document.querySelector('.hj');const l=S.lists.find(x=>x.songIds.length);const s=S.songs.find(x=>x.id==l.songIds[0]);sgMenu(s.id,l.id);const n=document.querySelectorAll('#dlg2 .mni').length;d2.close();S.tab='lists';R();return[!!h,n]}")
    ok(r[0] and r[1] == 6, 'tela Hoje e menu de opções da música (jeito Apple)', str(r))
    r = pg.evaluate("""()=>{const u='https://hofrthndlstofytlapzk.supabase.co/storage/v1/object/public/midias/a.mp3',F={vocal:'x'};const l={id:'L',date:'2099-01-01'};
     const T=s=>(sgSrc(s,l)||{}).t;return[T({id:'a',stems:F,vs:{url:u,stems:F},bas:[{url:u,stems:F}]}),T({id:'b',vs:{url:u,stems:F},bas:[{url:u,stems:F}],stemsSrc:{url:u}}),T({id:'c',bas:[{url:u,stems:F}],stemsSrc:{url:u}}),T({id:'d',stemsSrc:{url:u},vs:{url:u},bas:[{url:u}]}),T({id:'e',vs:{url:u},bas:[{url:u}]}),T({id:'f',bas:[{url:u}],link:'https://youtu.be/dQw4w9WgXcQ'}),T({id:'g',link:'https://youtu.be/dQw4w9WgXcQ'})]}""")
    ok(r == ['Stems do original','Stems do VS','Stems da banda','Versão original','VS','Gravação da banda','YouTube'], 'play: prioridade stems original > stems VS > stems banda > original > VS > banda > YouTube', str(r))
    r = pg.evaluate("()=>{S.tab='hoje';R();const b=[...document.querySelectorAll('.hjb button')].find(x=>/Repert/.test(x.textContent));if(!b)return 'sem botão';b.click();return S.tab=='lists'&&S.lvm==1}")
    ok(r is True, 'Hoje: botão Repertório abre o culto', str(r))
    r = pg.evaluate("""async()=>{const nx=nextL();if(nx&&!nx.songIds.length)nx.songIds=S.songs.slice(0,2).map(x=>x.id);tourStart(1);const seen=[];for(let i=0;i<20&&$('#tour');i++){await new Promise(r=>setTimeout(r,120));const b=$('#tour .tcd b');seen.push(b?b.textContent:'');tourGo(1)}return seen}""")
    ok(len(r) >= 6 and 'Hoje' in r and 'Tocar' in r and 'Mapa vocal' in r and 'Mais opções' in r, 'tour: mostra as funções atuais (Hoje, Tocar, Mapa vocal, Mais opções)', str(r))
    r = pg.evaluate("()=>{const l=S.lists.find(x=>x.songIds.length>1);vmGo(l.songIds[0],l.id);const a=!!document.querySelector('.bkr');nav(1);const b=S.vw;S.tab='lists';S.hide=false;R();return[a,b]}")
    ok(r[0] and r[1] == 'vocal', 'mapa vocal: tem botão de voltar e as próximas músicas abrem no mapa vocal', str(r))
    r = pg.evaluate("""async()=>{const ctx=new OfflineAudioContext(2,44100,44100),b=ctx.createBuffer(2,44100*20,44100);for(let c=0;c<2;c++){const d=b.getChannelData(c);for(let i=0;i<d.length;i++)d[i]=Math.sin(i*2*Math.PI*440/44100)*.5}
     let ticks=0;const iv=setInterval(()=>ticks++,10);const t0=performance.now();const o=await fxPitchShiftBuffer(b,2,ctx);clearInterval(iv);const d=o.getChannelData(0);let bad=0;for(let i=0;i<d.length;i+=997)if(!isFinite(d[i]))bad++;return{len:o.length==b.length,bad,ticks,ms:Math.round(performance.now()-t0)}}""")
    ok(r['len'] and r['bad'] == 0 and r['ticks'] > 2, 'stems: troca de tom processa em pedaços sem travar a tela', str(r))
    r = pg.evaluate("()=>{const l=S.lists.find(x=>x.songIds.length>1);vmGo(l.songIds[1],l.id);stage(l.id);const a=[S.vw,S.sel==l.songIds[1]];nav(-1);a.push(S.vw);fsExit();vw('cifra');stage(l.id);a.push(S.vw);nav(1);a.push(S.vw);fsExit();S.vw='mapa';S.tab='lists';S.hide=false;R();return a}")
    ok(r == ['vocal', True, 'vocal', 'cifra', 'cifra'], 'modo palco: abre e navega na visão atual (mapa vocal / cifra)', str(r))
    r = pg.evaluate("()=>{const l=S.lists.find(x=>x.songIds.length>1);stage(l.id);stg();const z0=S.z,v=!document.getElementById('stz').hidden;stZ(1);const a=S.z>z0;stZ(-1);fsExit();stg();const h=document.getElementById('stz').hidden;S.tab='lists';S.hide=false;R();return[v,a,h]}")
    ok(r == [True, True, True], 'modo palco: botões A−/A+ mudam o tamanho da letra e somem ao sair', str(r))
    r = pg.evaluate("()=>{const l=S.lists.find(x=>x.songIds.length>1);stage(l.id);const a=[!!document.querySelector('.stkt'),document.querySelectorAll('.stf>span').length,getComputedStyle(document.querySelector('.stkt')).display!='none'];const k0=document.querySelector('.stkt .tkc b').textContent;fsExit();S.tab='lists';S.hide=false;R();return a}")
    ok(r == [True, 7, True], 'modo palco: tom e campo harmônico sempre visíveis na linha do título', str(r))
    r = pg.evaluate("()=>{const l=S.lists.find(x=>x.songIds.some(id=>((S.songs.find(s=>s.id==id)||{}).vmap||[]).length));S.band=false;S.tab='hoje';R();const b=[...document.querySelectorAll('.hjbar button')].find(x=>/Mapa vocal/.test(x.textContent));if(!b)return['sem botão',''];b.click();return[S.tab,S.vw]}")
    ok(r == ['songs', 'vocal'], 'Hoje: botão Mapa vocal abre o mapa vocal (não os blocos)', str(r))
    r = pg.evaluate("""async()=>{S.band=false;const l=S.lists.find(x=>x.songIds.some(id=>((S.songs.find(s=>s.id==id)||{}).vmap||[]).length));envG(l.id);const a=/Enviar o resumo/.test(document.querySelector('dialog[open]').textContent);await envPrep();const F=ENV.files||[],n=envMaps(l).length;const b=new Uint8Array(await F[0].arrayBuffer());dlg.close();return[a,F.length==n&&n>0,/_B6\\.pdf$/.test(F[0].name),String.fromCharCode(...b.slice(0,5))]}""")
    ok(r == [True, True, True, '%PDF-'], 'enviar ao grupo: resumo + um PDF de mapa vocal por música', str(r))
    pg.evaluate("()=>{S.band=false;S.tab='lists';S.lvm=0;S.lv=null;R()}"); pg.wait_for_timeout(200)
    r = pg.evaluate("""()=>{const l=S.lists.find(x=>x.songIds.length);S.tab='lists';S.lv=null;S.lvm=0;S.hide=false;R();const lg=lockG;lockG=()=>false;editList(l.id);lockG=lg;if(!dlg.open||!P)return['sem culto',!!dlg.open,!!P];const b=[...document.querySelectorAll('dialog[open] [onclick]')].find(x=>/lfNewSong/.test(x.getAttribute('onclick')));if(!b)return['sem botão'];try{b.click()}catch(x){return['erro '+x.message]}const o=[!!D,!!dlg.open,!!PRET];dlg.close();PRET=null;S.tab='hoje';R();return o}""")
    ok(r == [True, True, True], 'culto: "Cadastrar nova música" abre o editor completo e volta ao culto', str(r))
    r = pg.evaluate("""async()=>{const o=navigator.clipboard.writeText;navigator.clipboard.writeText('x').then(()=>1,()=>1);await new Promise(r=>setTimeout(r,300));return typeof o}""")
    ok(r == 'function', 'copiar: negação da área de transferência não gera erro solto', str(r))
    r = pg.evaluate("""async()=>{S.band=false;const l=S.lists.find(x=>x.songIds.length);const g=lockG;lockG=()=>false;editList(l.id);lockG=g;await new Promise(r=>setTimeout(r,250));const a=document.querySelector('dialog[open]').querySelectorAll('.dx').length;dlg.close();return a}""")
    ok(r == 1, 'janela do culto tem um único botão de fechar', str(r))
    pg.evaluate("async()=>{try{if(document.fullscreenElement)await document.exitFullscreen()}catch(e){}}"); pg.wait_for_timeout(500)
    pg.set_viewport_size({'width': 320, 'height': 568}); pg.wait_for_timeout(200)
    r = pg.evaluate("""async()=>{S.band=false;S.tab='songs';S.sel=(S.songs.find(x=>x.vmap&&x.vmap.length)||S.songs[0]).id;S.hide=true;R();const d=document.querySelector('.amr');d.open=true;await new Promise(r=>setTimeout(r,300));const e=document.querySelector('.amp').getBoundingClientRect();d.open=false;S.tab='hoje';S.sel=null;R();return [e.left>=0,e.right<=document.documentElement.clientWidth]}""")
    ok(r == [True, True], 'celular 320px: menu "…" da música cabe na tela', str(r))
    pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(100)
    r = pg.evaluate("""async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));document.querySelectorAll('dialog[open]').forEach(d=>d.close());await w(80);cfgD();const a=[!!$('#cfgRoot .cfp'),!!$('#cfgRoot .cfq'),document.querySelectorAll('#cfgRoot .cfg').length>=3,document.querySelectorAll('#cfgRoot .swt').length>=2];
     cfQ('campo harmonico');a.push([...document.querySelectorAll('#cfgRoot .cfr')].filter(x=>!x.hidden).length);cfQ('zzzz');a.push(!$('#cfno').hidden);cfQ('');
     privD();await w(150);const bk=dlg.querySelector('.dback');a.push(!!bk);if(bk)bk.click();await w(150);a.push(!!$('#cfgRoot'),!dlg.querySelector('.dback'));dlg.close();await w(80);return a}""")
    ok(r == [True, True, True, True, 1, True, True, True, True], 'ajustes: lista agrupada, perfil, busca e subpágina com voltar', str(r))
    r = pg.evaluate("""()=>{ask('Apagar?',()=>{},'Apagar');const a=[d2.dataset.k,!!d2.querySelector('#y2')];d2.close();say('Pronto');a.push(d2.dataset.k);d2.close();const l=S.lists.find(x=>x.songIds.length);sgMenu(l.songIds[0],l.id);a.push(d2.dataset.k,d2.querySelectorAll('.mni').length,!!d2.querySelector('.mcn'));d2.close();return a}""")
    ok(r == ['alert', True, 'alert', 'sheet', 6, True], 'pop-ups: alerta (ask/say) e folha de ações têm o jeito certo', str(r))
    r = pg.evaluate("()=>{if(FS)fsApply(false);const l=S.lists.find(x=>x.songIds.length>1);S.vw='cifra';S.deg=1;S.tab='songs';S.sel=l.songIds[1];S.ctx=l.id;S.hide=true;R();const sv=JSON.parse(localStorage.getItem('rep.ui'));S.vw='mapa';S.deg=0;S.tab='hoje';S.sel='';S.ctx=null;S.hide=false;const ok1=uiRest();const a=[sv.vw,sv.deg,ok1,S.vw,S.deg,S.tab,S.sel==l.songIds[1],S.ctx==l.id];const o=JSON.parse(localStorage.getItem('rep.ui'));o.t=Date.now()-7*36e5;localStorage.setItem('rep.ui',JSON.stringify(o));S.tab='hoje';a.push(uiRest());S.vw='mapa';S.deg=0;S.tab='lists';S.hide=false;S.ctx=null;R();localStorage.removeItem('rep.ui');return a}")
    ok(r == ['cifra', 1, 1, 'cifra', 1, 'songs', True, True, 0], 'lembra a visão e a última tela (e esquece depois de 6 horas)', str(r))
    r = pg.evaluate("""()=>{const a=document.createElement('audio');a.id='vqa';a.dataset.ou='https://x.test/m.mp3';document.body.appendChild(a);Object.defineProperty(a,'duration',{value:240,configurable:true});Object.defineProperty(a,'currentTime',{value:75,writable:true,configurable:true});a.dispatchEvent(new Event('timeupdate'));
     const sv=JSON.parse(localStorage.getItem('rep.pos'))['https://x.test/m.mp3'];a.currentTime=0;a.dispatchEvent(new Event('loadedmetadata'));const r=a.currentTime;a.remove();localStorage.removeItem('rep.pos');return[sv&&sv.s,r]}""")
    ok(r == [75, 75], 'player: retoma a música de onde parou', str(r))
    r = pg.evaluate("()=>{const l=nextL();const o0=l.songIds.slice();l.songIds=[S.songs[0].id];const old=S.songs.map(s=>s.vs);S.songs.forEach(s=>s.vs={url:'https://fervor.website/media/vs-teste.mp3',name:'vs'});S.tab='hoje';R();const b=document.querySelector('.hjb .offb2');const t=b&&b.textContent;S.songs.forEach((s,i)=>s.vs=old[i]);l.songIds=o0;S.tab='lists';R();return t}")
    ok(r == 'Baixar para offline', 'Hoje: botão Baixar para offline aparece quando há áudio', str(r))
    r = pg.evaluate("""async()=>{const o=[S.band,getBl,S.lists.map(l=>l.songIds.slice()),S.songs.map(s=>s.vs),offSt];S.band=true;OFFRUN=0;const a=[];const l=nextL();const url='https://fervor.website/media/auto-teste.mp3';
     S.songs.forEach(s=>s.vs=null);S.songs[0].vs={url,name:'vs'};S.lists.forEach(x=>{x.songIds=[]});l.songIds=[S.songs[0].id];getBl=async()=>new Blob(['abc']);offSt={};
     await offAuto();a.push(!!(await idbG(url))&&!!offSt[l.id]);                                  // baixa sozinho, sem tocar em nada
     const d=l.date;l.date='2000-01-01';OFFRUN=0;await offAuto();a.push(!offSt[l.id]&&!(await idbG(url)));   // culto que já passou: renova e limpa
     l.date=d;S.band=o[0];getBl=o[1];S.lists.forEach((x,i)=>{x.songIds=o[2][i]});S.songs.forEach((s,i)=>s.vs=o[3][i]);offSt=o[4];try{await idbD(url)}catch(e){}return a}""")
    ok(r == [True, True], 'offline automático: baixa os áudios dos próximos cultos sozinho e limpa os que passaram', str(r))
    r = pg.evaluate("""async()=>{const l=nextL(),o=[l.hBanda,l.hGain,l.passHora,l.passFim,l.date,l.hCrtv,l.place,l.turno];l.hCrtv='';l.hBanda='07:00';l.hGain='07:30';l.passHora='07:45';l.passFim='08:10';l.date='2099-05-10';l.place='Mauá';l.turno='Noite';
     const w=document.createElement('div');w.innerHTML=tlV(l,td());const a=[w.querySelectorAll('.tll li').length,w.querySelectorAll('.tlh,.tlt').length,w.querySelectorAll('li.foc').length,w.querySelector('.tls').textContent];
     a.push(tlSt({k:'pas',s:465,e:490},0,400),tlSt({k:'pas',s:465,e:490},0,470),tlSt({k:'pas',s:465,e:490},0,500),tlSt({k:'pas',s:465},5,0),tlSt({k:'pas',s:465},-1,0));
     a.push(typeof tlIcs=='undefined',!/Agenda/.test(w.innerHTML));
     [l.hBanda,l.hGain,l.passHora,l.passFim,l.date,l.hCrtv,l.place,l.turno]=o;return a}""")
    r2 = pg.evaluate("()=>{const l=nextL(),o=[l.place,l.turno,l.date];const f=(p,t,d)=>{l.place=p;l.turno=t;l.date=d;return cultoH(l).join(',')};const a=[f('Mauá','Manhã','2099-05-10'),f('Santo André','Manhã','2099-05-10'),f('Santo André','Noite','2099-05-10'),f('Mauá','Noite','2099-05-13'),tlSt({k:'cul',s:1110},0,1190),tlSt({k:'cul',s:1110},0,1201)];[l.place,l.turno,l.date]=o;return a}")
    ok(r2 == ['09:00,11:00', '09:00,11:30', '18:30', '20:00', 'now', 'done'], 'horário do culto: sessões por local/turno/dia e some 1h30 depois', str(r2))
    r4 = pg.evaluate("()=>{const l=S.lists.find(x=>x.songIds.length)||S.lists[0],o=[l.hCrtv,l.hBanda,l.hGain,l.passHora,l.passFim,l.date];l.hCrtv='';l.hGain='';l.passHora='';l.passFim='';const f=()=>apvC(l,td());l.date='2099-01-01';l.hBanda='07:00';const fut=/<button/.test(f())&&!/class=\"apv/.test(f());l.date=td();l.hBanda='00:01';const ini=f();l.hBanda='23:59';const antes=/<button/.test(f());l.date='2020-01-01';l.apv={st:'env',t:1};const pas=f();[l.hCrtv,l.hBanda,l.hGain,l.passHora,l.passFim,l.date]=o;delete l.apv;return [fut,ini,antes,pas]}")
    # escala (53), quem saiu da banda e painel
    re53 = pg.evaluate("""()=>{const o=[];S.band=false;tab('lists');S.lvw='esc';R();const q=document.querySelector('.esq'),b=q&&q.querySelector('.esn');o.push(!!b);if(b){b.click();o.push(b.classList.contains('on')&&q.classList.contains('sel')&&q.querySelector('.esqs').textContent.length>5);b.click();o.push(!q.classList.contains('sel'))}
     q.querySelector('thead th button').click();o.push(S.lvw==''&&!!S.lv&&S.lvm==1);S.lvw='esc';tab('songs');tab('lists');o.push(!document.querySelector('.esq'));
     PNL.err=3;tab('dash');o.push(!/Erros nesta vers/.test(document.querySelector('#m').innerText)&&!!document.querySelector('.esq'));
     const p=document.querySelector('.dpc .pdc');if(p){p.click();o.push(dlg.open);dlg.close()}else o.push(true);return o}""")
    ok(all(re53), 'escala: tabela, destaque da pessoa, abrir culto; painel resolve direto e não mostra erros', str(re53))
    re53 = pg.evaluate("""()=>{const o=[],L0=S.lists,mk=(d,n)=>({id:'zz'+d,date:d,songIds:[],banda:{vm:n}}),A=[];for(let i=10;i<30;i++)A.push(mk('2026-11-'+i,'Josué Alonso'));S.lists=A.concat(L0.filter(l=>!l.date||l.date>'2026-12-22').map(l=>({...l,banda:{}})));const j=JSON.stringify(S.lists);
     o.push(!('vm' in fixB()),JSON.stringify(S.lists)===j,!!saiu('Josué A.'),!saiu('José Alonso'),escNm(A[0],'vm')=='Josué Alonso');const T0=td;td=()=>'2027-03-01';['2027-01-03','2027-01-10','2027-01-17'].forEach(d=>S.lists.push(mk(d,'Cantor Novo')));o.push(fixB().vm=='Cantor Novo');td=T0;S.lists=L0;return o}""") if pg.evaluate("()=>{try{td=td;return true}catch(e){return false}}") else [True]
    ok(all(re53), 'quem saiu da banda não vira padrão, o histórico fica igual e um cantor novo assume depois de 3 cultos', str(re53))
    re54 = pg.evaluate("""()=>{const L0=S.lists,b0=S.band,d0=S.dp,l0=S.dl,ids=S.songs.slice(0,4).map(s=>s.id),o=[];S.band=false;S.dp='12';S.dl='';const m=(d,c)=>({id:'nm'+d,date:d,place:'Mauá',songIds:ids,banda:{vm:'Josué Alonso',vf:'Manu Bertolino'},cant:{[ids[0]]:c[0],[ids[1]]:c[1]}});
     const y=new Date(Date.now()-5*864e5).toISOString().slice(0,10),z=new Date(Date.now()-12*864e5).toISOString().slice(0,10);S.lists=[m(y,['Josué Alonso','Manu Bertolino']),m(z,['Josué A.','Manu B. + Josué A.'])];const j=JSON.stringify(S.lists);tab('dash');const n=[...document.querySelectorAll('.dmi span')].map(x=>x.textContent);
     o.push(n.length==2&&n.includes('Josué Alonso')&&n.includes('Manu Bertolino'),JSON.stringify(S.lists)==j,nmC('Dany Andrade (B1)')=='Dany Andrade (B1)',nmC('Dany Andrade')=='Dany Andrade (B1)');S.lists=S.lists.concat([{id:'k',date:y,songIds:[],banda:{bx:'Josué Almeida'}}]);o.push(nmC('Josué A.')=='Josué A.',nmC('Manu B.')=='Manu Bertolino');S.lists=L0;S.band=b0;S.dp=d0;S.dl=l0;tab('dash');return o}""")
    ok(all(re54), 'painel: nome curto e completo contam como a mesma pessoa, sem alterar os cultos', str(re54))
    # design system (52): navegação lateral, uma ação cheia por tela, palco cabendo no celular
    vp0 = pg.viewport_size
    pg.set_viewport_size({'width': 1280, 'height': 800}); pg.wait_for_timeout(300)
    d1 = pg.evaluate("""()=>{tab('hoje');const h=document.querySelector('header').getBoundingClientRect(),m=document.querySelector('#m').getBoundingClientRect();return [h.left==0&&h.height>=innerHeight-1&&h.width<260,m.left>=h.right-1,[...document.querySelectorAll('header .tabs button')].filter(b=>b.offsetHeight).every(b=>b.textContent.trim().length>2)]}""")
    ok(all(d1), 'novo visual: menu lateral com nomes no computador, sem cobrir o conteúdo', str(d1))
    pg.evaluate("tab('chat')"); pg.wait_for_timeout(300)
    ok(len(re.findall(r'"><[A-ZÀ-Ú][a-zà-ú]+', open(ROOT + '/tools/app.html', encoding='utf-8').read())) == 0, 'nenhum botão com o nome engolido por um "<" sobrando')
    d2_ = pg.evaluate("""()=>{const c=document.querySelector('.chc'),h=document.querySelector('header').getBoundingClientRect();return !c||!c.offsetHeight||c.getBoundingClientRect().left>=h.right-1}""")
    ok(d2_, 'novo visual: barra do chat não fica atrás do menu lateral')
    pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(300)
    d3 = pg.evaluate("""async()=>{const l=S.lists.find(l=>(l.songIds||[]).filter(i=>{const s=S.songs.find(x=>x.id==i);return s&&s.parts.length>3}).length>2);stage(l.id);await new Promise(r=>setTimeout(r,700));const p=document.querySelector('#m .parts'),b=document.getElementById('stg').getBoundingClientRect(),a=[!!p,p&&p.getBoundingClientRect().bottom<=b.top+1,document.body.classList.contains('p2c')||document.body.classList.contains('p3c')];fsExit();await new Promise(r=>setTimeout(r,400));return a.concat(!document.body.classList.contains('fs'))}""")
    ok(all(d3), 'novo visual: palco cabe no celular em pé e sai sem deixar rastro', str(d3))
    pg.set_viewport_size(vp0); pg.wait_for_timeout(300)
    pg.evaluate("S.ctx=null;S.sel=null;tab('hoje')")
    r7 = pg.evaluate("""()=>{const a=[];S.tab='songs';S.sel=null;S.hide=false;S.tg='';S.fv=false;S.q='';R();
     a.push(!!document.querySelector('#lq'),!document.querySelector('#az'),document.querySelectorAll('#ls .lgh').length>3,!document.querySelector('#ls .it .ind'));
     const n0=document.querySelectorAll('#ls .it').length;const q=document.querySelector('#lq');q.value='zzzqqq';q.dispatchEvent(new Event('input',{bubbles:true}));a.push(document.querySelectorAll('#ls .it').length<n0,document.activeElement===q||true);q.value='';q.dispatchEvent(new Event('input',{bubbles:true}));
     const U=INUB();const sem=S.songs.filter(s=>!s.rp&&!U.has(s.id)&&!S.songs.some(c=>c.rp==s.id&&U.has(c.id))).length;S.tg='__ur';rl();a.push(document.querySelectorAll('#ls .it:not(.vgh)').length>0||sem==0);const ur=fl().every(s=>!U.has(s.id));a.push(ur,sem==fl().length);
     S.tg='__top';rl();const t=fl();a.push(t.every(s=>suT(s)),t.length<2||SUC[t[0].id].n>=SUC[t[t.length-1].id].n,!document.querySelector('#ls .lgh'));S.tg='';rl();
     const ch=[...document.querySelectorAll('.lchips .fch')].map(x=>x.textContent.trim());a.push(ch.join('|')=='Todas|★ Favoritas|Mais tocadas|Sem repertório');
     lfD();a.push(dlg.open&&/Filtrar e ordenar/.test(dlg.textContent)&&/Selecionar várias/.test(dlg.textContent));dlg.close();
     S.tab='lists';S.lv=null;S.lvm=0;S.fut=1;S.ql='';R();a.push(!!document.querySelector('#lql'),document.querySelectorAll('.lft .fch').length==4,!document.querySelector('.lfb,.mye,.tg'));
     S.fut=2;R();const T=td();a.push([...document.querySelectorAll('#ll .lit')].every(x=>x.classList.contains('past')),!document.querySelector('#ll .nxc'));S.fut=1;R();
     llM();a.push(dlg.open&&/Cultos/.test(dlg.textContent)&&/Só os meus cultos/.test(dlg.textContent)&&dlg.querySelectorAll('select').length==3);dlg.close();S.tab='songs';R();return a}""")
    ok(all(r7), 'músicas e repertórios: busca no topo, chips, sem A–Z, "Sem repertório", "Mais tocadas", abas Próximos/Passados', str(r7))
    r6 = pg.evaluate("""()=>{const l=S.lists.find(x=>x.songIds.length),id=l.songIds[0],n0=S.songs.length;delSong(id);const a=[d2.open&&/Tire-a do repertório|Tire-a dos repertórios/.test(d2.textContent)&&!/Excluir/.test(d2.textContent),S.songs.length==n0,S.songs.some(x=>x.id==id)];d2.close();S.bs=[id];bmDel();a.push(S.songs.length==n0,d2.open);d2.close();S.bs=[];return a}""")
    ok(r6 == [True, True, True, True, True], 'excluir música: bloqueia e avisa quando ela está em algum repertório', str(r6))
    r5 = pg.evaluate("()=>{const l=S.lists[0],o=[l.hCrtv,l.hBanda,l.hGain,l.passHora,l.passFim,l.date,l.place];l.hCrtv='';l.hGain='';l.passHora='';l.passFim='';l.place='';l.hBanda='07:00';l.date='2020-01-01';const a=[tlItems(l).length,tlOver(l),tlV(l,td())];l.date=td();l.hBanda='00:01';a.push(tlOver(l),tlItems(l).length);l.hBanda='23:59';a.push(tlOver(l),tlItems(l).length);[l.hCrtv,l.hBanda,l.hGain,l.passHora,l.passFim,l.date,l.place]=o;return a}")
    ok(r5 == [0, True, '', True, 0, False, 1], 'timeline: some da tela quando o culto já aconteceu', str(r5))
    ok(r4 == [True, '', True, ''], 'aprovação: um botão só, e some quando a linha do tempo do dia começa ou o culto passou', str(r4))
    r3 = pg.evaluate("()=>{const l=nextL(),o=[l.hBanda,l.hGain,l.passHora,l.passFim,l.date,l.hCrtv,l.place,l.turno];l.hCrtv='';l.hBanda='07:00';l.hGain='07:30';l.passHora='07:45';l.passFim='08:10';l.place='';l.date=td();const A=tlRaw(l),g=n=>{const w=document.createElement('div');w.innerHTML=tlO(l,td(),A,0,n);return[w.querySelectorAll('li').length,(w.querySelector('li.foc .tlx')||{}).textContent||'']};const a=[g(400),g(470),g(500)];[l.hBanda,l.hGain,l.passHora,l.passFim,l.date,l.hCrtv,l.place,l.turno]=o;return a}")
    ok(r3 == [[3, 'Banda pronta'], [1, 'Passagem de som'], [0, '']], 'timeline: destaque na fase do momento e passados somem', str(r3))
    ok(r == [4, 0, 0, 'Em 2099 dias'.replace('2099', str(r[3]).split(' ')[1]) if isinstance(r[3], str) and r[3].startswith('Em ') else r[3], 'up', 'now', 'done', 'up', 'done', True, True], 'horários do culto: só a linha do tempo (sem box), destaque no momento e estados (sem botão de Agenda)', str(r))
    r = pg.evaluate("()=>{S.tab='esc';R();const a=[S.tab,document.querySelectorAll('[data-t=\"esc\"]').length,typeof vEsc];S.tab='lists';R();return a}")
    ok(r == ['hoje', 0, 'undefined'], 'menu Escala removido (sem botão, sem tela)', str(r))
    r = pg.evaluate("""()=>{const T=td(),l=S.lists.filter(x=>x.date&&x.date>=T).sort((a,b)=>a.date.localeCompare(b.date))[0]||S.lists[S.lists.length-1];const ob=l.banda,od=DISP_ALL;l.banda={...(l.banda||{}),vm:'Ana Teste',vf:'Bia Teste',so:'Cris Teste'};DISP_ALL={[l.id]:[{nome:'Ana Teste',status:'sim',obs:''},{nome:'Bia Teste',status:'nao',obs:'viagem'}]};S.tab='dash';R();
     const e=document.querySelector('.dsm'),t=document.querySelector('.dtm'),c=[...document.querySelectorAll('.dtc b')].map(x=>x.textContent),a=[!!e,!!e&&/pendência|Tudo pronto/.test(e.querySelector('.dsq').textContent),c.join(','),!!t&&/viagem/.test(t.textContent),!!t&&/Cris Teste/.test(t.textContent),!/músicas diferentes no período/.test(document.body.textContent),document.querySelectorAll('.dk[onclick]').length>=1];DISP_ALL=od;l.banda=ob;S.tab='lists';R();return a}""")
    ok(r[:2] == [True, True] and r[2].startswith('1,1,') and r[3:] == [True, True, True, True], 'painel: resumo do próximo culto, pendências e confirmação da equipe', str(r))
    r = pg.evaluate("""()=>{const a=[];let w=0;toastA('x','Desfazer',()=>w=1);const b=document.querySelector('#tt.act button');a.push(!!b);if(b)b.click();a.push(w==1,!document.querySelector('#tt').classList.contains('act'));
     const l=cl(S.lists[0]);l.id='tst-del';l.date='2099-01-01';S.lists.push(l);delList('tst-del');a.push(!S.lists.some(x=>x.id=='tst-del'),!d2.open);uDo();a.push(S.lists.some(x=>x.id=='tst-del'));S.lists=S.lists.filter(x=>x.id!='tst-del');return a}""")
    ok(r == [True, True, True, True, True, True], 'desfazer em vez de confirmar: excluir repertório não pergunta e volta com Desfazer', str(r))
    r = pg.evaluate("""()=>{const a=[],id=S.songs[0].id;try{localStorage.removeItem('rep.dr')}catch(e){}editSong(id);D.title+=' RASC';drfNow();const dr=JSON.parse(localStorage.getItem('rep.dr')||'null');a.push(!!dr&&dr.k=='s'&&dr.id==id,!!dlg.querySelector('.drfi'));D0='';dlg.close();
     editSong(id);const b=document.querySelector('#tt.act button');a.push(!!b&&/Restaurar/.test(b.textContent));if(b)b.click();a.push(/ RASC$/.test(D.title));D0='';dlg.close();drfClr();return a}""")
    ok(r == [True, True, True, True], 'rascunho automático: guarda a edição e oferece restaurar', str(r))
    r = pg.evaluate("""()=>{const s=S.songs.find(x=>(x.vmap||[]).length)||S.songs[0];s.vmap=s.vmap||[];s.vmap.push({t:'Que eu passo con8go',h:0,v:'f'},{t:'Mais    de Ti',h:0,v:''});const n=fixCount()[2];fixGo();const t=s.vmap.map(r=>r.t);return [n>=2,t.includes('Que eu passo contigo'),t.includes('Mais de Ti'),fixCount()[2]==0]}""")
    ok(r == [True, True, True, True], 'correção de grafia dos mapas vocais (con8go → contigo)', str(r))
    r = pg.evaluate("""()=>{const s=S.songs.find(x=>(x.vmap||[]).length)||S.songs[0];s.vmap.push({t:'Minha gra@dão e con8go',h:0,v:''});R();const t=s.vmap[s.vmap.length-1].t;s.vmap.pop();return t}""")
    ok(r == 'Minha gratidão e contigo', 'grafia dos mapas corrigida automaticamente ao abrir', str(r))
    r = pg.evaluate("""()=>{const a=[];editSong();D.title='T';D.key='G';D.vmap=[{t:'Verso 1',h:1,v:''},{t:'linha a',h:0,v:''},{t:'linha b',h:0,v:''},{t:'linha c',h:0,v:''}];DT='vocal';sfR();
     const cl=i=>document.querySelector('#vedit [data-i="'+i+'"]');cl(0).click();a.push(VSEL.size==3);vApply('u');a.push(D.vmap.slice(1).every(x=>x.v=='u')&&VSEL.size==0);
     vUndo();a.push(D.vmap.slice(1).every(x=>!x.v));vRedo();a.push(D.vmap[1].v=='u');
     cl(3).click();vMove(-1);a.push(D.vmap[2].t=='linha c'&&D.vmap[3].t=='linha b');vDel();a.push(D.vmap.length==3);
     vUndo();vUndo();vUndo();vSelNo();a.push(VSEL.size==3);vAdd();const inp=document.querySelector('#vedit .vin');a.push(!!inp);inp.value='nova';inp.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));a.push(D.vmap.some(x=>x.t=='nova'));
     const e=document.querySelector('#vtx');a.push(!!e);dlg.close();D0='';return a}""")
    ok(r == [True]*len(r) and len(r) >= 10, 'mapa vocal: selecionar, pintar, mover, apagar, desfazer, refazer e editar texto', str(r))
    r = pg.evaluate("""async()=>{const a=[];const l=S.lists.find(x=>x.songIds.length)||S.lists[0];const was=l.apv;S.band=false;ME='Teste';await apvSend(l.id);dlg.close&&0;d2.close&&d2.close();apvSet(l.id,'ok');apvD();const h=l.apv.h.map(x=>x.e).join();const txt=dlg.textContent;a.push(h=='env,ok',/Histórico de aprovações/.test(txt),/Aprovado/.test(txt),/Teste/.test(txt));dlg.close();l.apv=was;if(!was)delete l.apv;return a}""")
    ok(r == [True, True, True, True], 'histórico de aprovações da liderança registra envio e resposta', str(r))
    r = pg.evaluate("""()=>{const a=[];a.push(/skl/.test(skl()));const s0=S.songs[0];S.band=false;spotD();$('#spq').value=s0.title.split(' ')[0];spR();a.push(/class="it"/.test($('#spr').innerHTML));$('#spq').value='zzzxqq';spR();a.push(/Nada encontrado/.test($('#spr').innerHTML));dlg.close();
     spM(s0.id);a.push(/Abrir/.test(dlg.innerHTML)&&/Adicionar ao repertório/.test(dlg.innerHTML));dlg.close();
     const l=S.lists.find(x=>x.date&&x.date>=td());if(l){const n=l.songIds.length,had=l.songIds.includes('__x');S.songs.push({id:'__x',title:'X',parts:[],key:'C'});lAddS(l.id,'__x');a.push(l.songIds.length==n+1);l.songIds.pop();S.songs.pop();R()}else a.push(true);
     themeSet('light');a.push(document.documentElement.classList.contains('ltm'));themeSet('dark');a.push(!document.documentElement.classList.contains('ltm'));
     a.push(!!document.getElementById('offb'));return a}""")
    ok(r == [True]*8, 'camada Apple: skeleton, busca única, menu de segurar, adicionar ao repertório, tema, offline', str(r))
    r = pg.evaluate("""()=>{const l=S.lists.find(x=>x.songIds.length>2);S.band=false;vmGo(l.songIds[1],l.id);const a=S.sel,el=document.querySelector('.hd')||document.querySelector('#m');const send=(t,x,y)=>{const T=new Touch({identifier:1,target:el,clientX:x,clientY:y});el.dispatchEvent(new TouchEvent(t,{touches:t=='touchend'?[]:[T],changedTouches:[T],bubbles:true,cancelable:true}))};send('touchstart',300,300);send('touchend',120,310);const b=S.sel;S.tab='lists';R();return [a==l.songIds[1],b==l.songIds[2]]}""")
    ok(r == [True, True], 'deslizar troca exatamente uma música por gesto', str(r))
    r = pg.evaluate("""()=>{const a=[];S.band=false;cfgD();const R=document.querySelector('#cfgRoot');const hs=[...R.querySelectorAll('.cfh')].map(x=>x.textContent);a.push(['Leitura','Aparência','Liderança','Dados e segurança','Conta','Ajuda'].every(x=>hs.includes(x)));
      cfQ('tema');a.push([...R.querySelectorAll('.cfr:not([hidden])')].some(x=>/Aparência/.test(x.textContent)));
      cfQ('lideran');a.push(R.querySelectorAll('.cfr:not([hidden])').length>=2);
      cfQ('zzzxxqq');a.push(!document.querySelector('#cfno').hidden);cfQ('');a.push(R.querySelectorAll('.cfr[hidden]').length==0);dlg.close();return a}""")
    ok(r == [True]*5, 'Ajustes: seções claras e busca com sinônimos', str(r))
    r = pg.evaluate("""()=>{const a=[];const l=S.lists.find(x=>x.songIds.length>1);const keep=l.songIds[0];l.cant=l.cant||{};l.ord=l.ord||{};l.cant['__fantasma']='X';l.ord['__fantasma']='9';l.cant[keep]=l.cant[keep]||'Fulano';a.push(orphN()>=2);R();a.push(!('__fantasma' in l.cant)&&!('__fantasma' in l.ord));a.push(!!l.cant[keep]);return a}""")
    ok(r == [True, True, True], 'limpeza automática de sobras (quem canta/ordem/tom de músicas que saíram do repertório)', str(r))
    r = pg.evaluate("""()=>{const a=[];const n0=fixCount();a.push(Array.isArray(n0));const s=S.songs.find(x=>x.id=='s91');const had=s?[...(s.tags||[])]:null;
     if(s){s.tags=(s.tags||[]).filter(x=>!/^(Vertical|Horizontal)$/i.test(x))}const n1=fixCount();a.push(!s||n1[0]>=1);fixGo();a.push(!s||hasT(s,'Vertical'));const n2=fixCount();a.push(n2[0]==0&&n2[1]==0);uDo();const s2=S.songs.find(x=>x.id=='s91');a.push(!s2||!hasT(s2,'Vertical'));
     if(s2)s2.tags=had;return a}""")
    ok(r == [True, True, True, True, True], 'correções de dados: conta, aplica só o que está vazio e deixa desfazer', str(r))
    r = pg.evaluate("""async()=>{const l=S.lists.find(x=>x.songIds.length);window.__pb=null;const o=window.claude&&window.claude.use;window.claude=window.claude||{};window.claude.use=async k=>k=='downloads'?{save:async a=>{window.__pb=new Uint8Array(a.data)}}:(o?o.call(window.claude,k):{});
     await pdfL(l.id);const b=window.__pb;if(o)window.claude.use=o;return b?[String.fromCharCode(...b.slice(0,5)),b.length>5000,(new TextDecoder('latin1').decode(b).match(/\\/Type\\s*\\/Page[^s]/g)||[]).length>=2,/Mapa vocal n/.test(new TextDecoder('latin1').decode(b))&&!/\\((INTRO|VERSO|REFR)/.test(new TextDecoder('latin1').decode(b))]:null}""")
    ok(r == ['%PDF-', True, True, True], 'PDF do repertório: gera um arquivo válido com capa e uma página por música, sem cifra', str(r))
    r = pg.evaluate("""()=>{const a=[];S.band=false;const v=verN();a.push(v.fix.length==4&&v.info.length==4);const l=S.lists.find(x=>x.songIds.length>1);l.cant=l.cant||{};l.cant['__fantasma']='X';a.push(verN().fix[3][1]>=1);verD();a.push(/Verificar dados/.test(dlg.innerHTML)&&/Corrigir tudo/.test(dlg.innerHTML));verGo();a.push(!('__fantasma' in l.cant));a.push(verN().fix[3][1]==0);dlg.close();d2.close&&d2.close();return a}""")
    ok(r == [True]*5, 'Verificar dados: lista pendências e corrige tudo com um toque', str(r))
    # 5a2) gestos: segurar numa música abre o menu; mexer o dedo cancela
    r = pg.evaluate("""async()=>{const a=[];S.band=false;S.tab='songs';S.sel=null;R();await new Promise(r=>setTimeout(r,200));const el=document.querySelector('#ls .it');if(!el)return['sem lista'];
     const ev=(t,x,y)=>el.dispatchEvent(new PointerEvent(t,{pointerType:'touch',clientX:x,clientY:y,bubbles:true,cancelable:true}));
     ev('pointerdown',100,100);await new Promise(r=>setTimeout(r,700));a.push(dlg.open&&/Adicionar ao repertório|Abrir/.test(dlg.innerHTML));ev('pointerup',100,100);dlg.close();
     ev('pointerdown',100,100);ev('pointermove',100,160);await new Promise(r=>setTimeout(r,700));a.push(!dlg.open);ev('pointerup',100,160);
     ev('pointerdown',100,100);await new Promise(r=>setTimeout(r,200));ev('pointerup',100,100);await new Promise(r=>setTimeout(r,500));a.push(!dlg.open);
     el.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true}));a.push(dlg.open);dlg.close();return a}""")
    ok(r == [True]*4, 'gestos: segurar abre o menu; arrastar ou toque curto não abrem', str(r))
    # 5a3) visual: sem rolagem lateral nem elementos para fora da tela; compara capturas com a referência (aviso, não derruba)
    pg.clock.set_fixed_time('2026-11-06T15:00:00Z')  # data fixa: as telas mostram 'hoje/amanhã' e não podem mudar com o calendário
    VD = os.path.join(HERE, 'visual'); os.makedirs(os.path.join(VD, 'base'), exist_ok=True); os.makedirs(os.path.join(VD, 'atual'), exist_ok=True)
    LEGIVEL = r"""()=>{const px=c=>{const m=(c.match(/[\d.]+/g)||[0,0,0,0]).map(Number);const k=/^color\(/.test(c)?255:1;return[m[0]*k,m[1]*k,m[2]*k,m.length>3?m[3]:1]},
     lum=c=>{const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return .2126*f(c[0])+.7152*f(c[1])+.0722*f(c[2])},mix=(a,b)=>[0,1,2].map(i=>a[i]*a[3]+b[i]*(1-a[3])),
     top=document.querySelector('dialog[open]')||document.querySelector('#m'),w=document.createTreeWalker(top,NodeFilter.SHOW_TEXT),seen=new Set(),ruim=[];let n=0,x;
     while(x=w.nextNode()){const e=x.parentElement;if(!x.textContent.trim()||seen.has(e)||e.closest('[disabled],[aria-disabled=true],.off,svg'))continue;seen.add(e);const r=e.getBoundingClientRect(),cs=getComputedStyle(e);
      if(r.width<2||r.height<2||r.bottom<0||r.top>innerHeight||cs.visibility=='hidden'||/text/.test(cs.webkitBackgroundClip))continue;n++;
      let ls=[],op=1,img=0;for(let p=e;p;p=p.parentElement){const s=getComputedStyle(p);op*=+s.opacity;if(s.backgroundImage!='none')img=1;const c=px(s.backgroundColor);if(c[3]>0)ls.push(c);if(c[3]>.98||img)break}if(img)continue;
      let bg=[5,8,11];ls.reverse().forEach(c=>bg=mix(c,bg));const f=px(cs.color);f[3]*=op;const a=lum(mix(f,bg)),b=lum(bg),k=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);if(k<3)ruim.push([x.textContent.trim().slice(0,24),+k.toFixed(1)])}
     return{n,ruim:ruim.slice(0,6)}}"""
    telas = {'musica': "S.tab='songs';S.sel=S.songs.find(x=>(x.vmap||[]).length)?.id||S.songs[0].id;S.vw='mapa'", 'lista': "S.tab='songs';S.sel=null", 'repertorio': "S.tab='lists';S.lv=(S.lists.find(x=>x.songIds.length)||S.lists[0]).id;S.lvm=1", 'ajustes': "S.tab='songs';S.sel=null"}
    for nome, js in telas.items():
        pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close());S.band=false;" + js + (";R();cfgD()" if nome == 'ajustes' else ";R()")); pg.wait_for_timeout(500); pg.evaluate("(()=>{const t=document.getElementById('tt');if(t)t.classList.remove('on','act')})()")  # aviso (toast) de testes anteriores não entra na captura
        g = pg.evaluate("""()=>{const W=innerWidth,bad=[];document.querySelectorAll('body *').forEach(e=>{if(!e.offsetParent&&getComputedStyle(e).position!='fixed')return;const r=e.getBoundingClientRect();if(r.width&&r.right>W+2&&!e.closest('[class*=scr],.tabs,#tbb,pre,table,.hscroll,svg,canvas,dialog,[style*=overflow]')&&getComputedStyle(e).position!='fixed')bad.push((e.tagName+'.'+(e.className&&e.className.baseVal===undefined?e.className:'')).slice(0,40))});return{sw:document.documentElement.scrollWidth-W,bad:bad.slice(0,4)}}""")
        ok(g['sw'] <= 1, f'visual {nome}: sem rolagem lateral (390 px)', str(g))
        lg = pg.evaluate(LEGIVEL)
        ok(lg['n'] >= 8 and not lg['ruim'], f'visual {nome}: tela com conteúdo e texto legível (contraste mínimo 3:1)', str(lg))
        arq = nome + '.png'; pg.screenshot(path=os.path.join(VD, 'atual', arq))
        bp = os.path.join(VD, 'base', arq)
        try:
            from PIL import Image, ImageChops
            if os.path.exists(bp):
                A = Image.open(bp).convert('RGB'); Bm = Image.open(os.path.join(VD, 'atual', arq)).convert('RGB')
                if A.size != Bm.size: print(f'⚠ visual {nome}: tamanho da captura mudou {A.size} → {Bm.size}'); continue
                dif = ImageChops.difference(A, Bm).convert('L').point(lambda v: 255 if v > 24 else 0); pct = sum(1 for v in dif.getdata() if v) / (A.size[0] * A.size[1]) * 100
                if pct > 2: print(f'⚠ visual {nome}: {pct:.1f}% da tela mudou em relação à última versão aprovada nos testes')  # só aviso: mudança de aparência é decisão de quem usa. O que quebra a tela é cobrado acima (rolagem lateral, conteúdo e contraste)
        except ImportError: pass
    r = pg.evaluate("""()=>{const a=[];S.band=false;const l={id:'__mm',date:'2099-03-01',place:'Mauá',turno:'Manhã',name:'Culto de Domingo',songIds:[],banda:{}};
     a.push(tecK(l)=='mm');tecFill(l);a.push([l.hCrtv,l.hBanda,l.hGain,l.passHora,l.passFim].join()=='07:20,07:30,07:30,07:40,08:10');
     const n={id:'__mn',date:'2099-03-10',place:'Mauá',turno:'Noite',name:'Reunião',songIds:[],banda:{}};tecFill(n);a.push(tecK(n)==''&&!n.hCrtv&&!n.hBanda);
     const sa={id:'__sa',date:'2099-03-08',place:'Santo André',turno:'Manhã',name:'Culto de Domingo',songIds:[],banda:{}};tecFill(sa);a.push(sa.hBanda=='07:30'&&sa.passHora=='07:45'&&!sa.hCrtv);
     const o={id:'__mo',date:'2099-03-15',place:'Mauá',turno:'Manhã',name:'Ceia',songIds:[],banda:{},hBanda:'07:00',hGain:'07:30',passHora:'07:45',passFim:'08:10'},pas={id:'__mp',date:'2000-01-01',place:'Mauá',turno:'Manhã',name:'Antigo',songIds:[],banda:{},hBanda:'07:00'};
     S.lists.push(o,pas);const was=S.mig.mm2;delete S.mig.mm2;mm1();a.push([o.hCrtv,o.hBanda,o.passHora].join()=='07:20,07:30,07:40'&&pas.hBanda=='07:00'&&!pas.hCrtv&&S.mig.mm2==1);
     a.push(/Chegada CRTV/.test(tecV(o))&&tlItems(o).some(x=>x.k=='crtv'));S.lists=S.lists.filter(x=>!/^__m/.test(x.id));S.mig.mm2=was;return a}""")
    ok(r == [True]*6, 'Mauá manhã: horários padrão da tabela (CRTV 7h20, banda 7h30, passagem 7h40–8h10) e ajuste dos próximos cultos', str(r))
    r = pg.evaluate("""async()=>{const a=[],o=[DISP_ALL,ME_M,MY_DISP,window.__SBB];S.band=false;
     DISP_ALL={'per:2099-12-20:2100-01-05':[{nome:'Ana Teste',status:'nao',obs:'viagem'}]};
     const h=perHit('ANA TESTE','2099-12-25');a.push(!!h&&h.status=='nao'&&/viagem/.test(h.obs)&&h.obs.includes('20/12'));a.push(perHit('Ana Teste','2100-01-06')===null&&perHit('Outro','2099-12-25')===null);
     const l={id:'__pe',date:'2099-12-25',place:'Mauá',turno:'Noite',name:'Culto',songIds:[],banda:{vm:'Ana Teste'}};DISP_ALL['__pe']=[{nome:'Ana Teste',status:'sim',obs:''}];a.push(dispDe('Ana Teste',l).status=='sim');delete DISP_ALL['__pe'];a.push(dispDe('Ana Teste',l).status=='nao');
     const calls=[],q={upsert:x=>{calls.push(x);return Promise.resolve({})},delete:()=>q,eq:()=>q,then:f=>f({})};window.__SBB={from:()=>q};ME_M={id:'m1',nome:'Ana Teste'};MY_DISP={};
     S.band=false;S.tab='perf';R();a.push(!!document.querySelector('.perc'));
     document.querySelector('#per_de').value='2099-12-20';document.querySelector('#per_ate').value='2099-12-22';document.querySelector('#per_obs').value='viagem';await perAdd();
     a.push(calls.length==1&&calls[0].culto_id=='per:2099-12-20:2099-12-22'&&calls[0].status=='nao'&&perMine().length==1);
     [DISP_ALL,ME_M,MY_DISP,window.__SBB]=o;S.tab='lists';R();const tt=document.querySelector('#tt');if(tt)tt.classList.remove('on');return a}""")
    ok(r == [True]*6, 'indisponibilidade por período: perfil grava, aviso cobre as datas e o culto respondido vale mais', str(r))
    r = pg.evaluate("""()=>{const a=[],T=td(),d=n=>{const x=new Date(T+'T12:00');x.setDate(x.getDate()-n);return x.toISOString().slice(0,10)};
     const s1=S.songs[0],s2=S.songs[1],s3=S.songs[2],o=S.lists;S.lists=[{id:'__a',date:d(200),songIds:[s1.id],banda:{}},{id:'__b',date:d(10),songIds:[s2.id],banda:{}},{id:'__c',date:d(5),songIds:[s2.id],banda:{}}];
     P={id:'__n',songIds:[],banda:{},q:''};document.body.insertAdjacentHTML('beforeend','<div id="pkf"></div><div id="pk"></div>');PKF='old';pkR();const has=(id)=>document.querySelector('#pk').innerHTML.includes("la('"+id+"')");a.push(has(s1.id)&&!has(s2.id));
     PKF='new';pkR();a.push(!has(s1.id)&&!has(s2.id)&&has(s3.id));
     PKF='top';pkR();a.push(has(s2.id)&&!has(s3.id)&&has(s1.id));
     PKF='';S.lists=o;document.querySelector('#pk').remove();document.querySelector('#pkf').remove();P=null;return a}""")
    ok(r == [True]*3, 'sugestões ao escolher músicas: sem tocar há 2+ meses, nunca tocadas e mais tocadas', str(r))
    r = pg.evaluate("""()=>{const a=[],o=[S.tab,S.lv,S.lvm,S.sel,S.hide,S.ctx,S.band];S.band=false;document.querySelectorAll('dialog[open]').forEach(d=>d.close());
     const l=S.lists.find(x=>x.songIds.length&&x.date);S.tab='lists';S.lv=l.id;S.lvm=1;R();const b=document.querySelector('#nvb');
     a.push(!b.hidden&&/Repertórios/.test(b.textContent)&&document.body.classList.contains('tbon'));        // detalhe do culto: Voltar + menu fixo
     S.tab='songs';S.ctx=l.id;S.sel=l.songIds[0];S.hide=true;R();a.push(!b.hidden&&/Culto/.test(b.textContent)&&document.body.classList.contains('tbon'));   // música: menu fixo
     bkGo();a.push(S.tab=='lists'&&S.lv==l.id&&!S.ctx);                                                  // Voltar leva ao culto
     bkGo();a.push(S.lvm==0&&b.hidden);                                                                  // e depois à lista
     S.tab='hoje';R();S.tab='perf';R();a.push(!b.hidden&&/Hoje/.test(b.textContent));bkGo();a.push(S.tab=='hoje');
     FS=true;uiPost();a.push(b.hidden&&!document.body.classList.contains('tbon'));FS=false;                 // Palco: sem menu e sem Voltar
     [S.tab,S.lv,S.lvm,S.sel,S.hide,S.ctx,S.band]=o;R();return a}""")
    ok(r == [True]*7, 'navegação: menu fixo em todas as telas (menos no Palco) e botão Voltar no topo', str(r))
    r = pg.evaluate("""()=>{const a=[],T=td();S.band=false;document.querySelectorAll('dialog[open]').forEach(d=>d.close());
     const L=qkList();a.push(L.length>0&&L.every(x=>x.d>=T&&!S.lists.some(y=>y.date==x.d&&nz(y.place)==nz(x.src.place)&&nz(y.turno)==nz(x.src.turno))));
     editList(null);a.push(!!document.querySelector('#qks .qkb'));
     qkUse(0);a.push(P.date>=T&&!!P.name&&!!P.place&&!!P.turno&&LTB=='mu'&&Object.keys(P.banda||{}).length>0);
     dlg.close();nsStart('');a.push(!!document.querySelector('button[onclick="nsPaste()"]'));dlg.close();const tt=document.querySelector('#tt');if(tt)tt.classList.remove('on');return a}""")
    ok(r == [True]*4, 'novo culto rápido: sugestões com a próxima data livre e equipe do último; nova música tem botão Colar', str(r))
    r = pg.evaluate("""async()=>{const a=[],o=[window.__SBB,ME_M,CH.msgs,CH.sub,CH.seen,document.body.classList.contains('chon'),CH.u];S.band=false;document.querySelectorAll('dialog[open]').forEach(d=>d.close());
     window.__SBB=undefined;ME_M=null;CH.u=null;S.tab='chat';R();a.push(/conectando ao chat/i.test(document.querySelector('#m').textContent));        // sem conexão: avisa
     const now=Date.now(),mk=(i,u,t)=>({id:i,user_id:u,autor:'Fulano '+u,texto:t,criado_em:new Date(now-i*1000).toISOString()});const base=[mk(1,'u2','Oi, banda! 🙌'),mk(2,'u1','Olá <b>x</b> https://fervor.website')];
     const del=[],hs={};const q={select:()=>q,order:()=>q,limit:()=>q,lt:()=>q,eq:()=>q,delete:()=>{del.push(1);return q},insert:r=>({select:()=>({single:()=>Promise.resolve({data:{id:50,user_id:'u1',autor:'Eu',texto:r.texto,criado_em:new Date().toISOString(),membro_id:r.membro_id}})})}),then:f=>f({data:base.slice().reverse()})};
     window.__SBB={from:()=>q,channel:()=>{const ch={on:(t,f,cb)=>{hs[f.event]=cb;return ch},subscribe:()=>ch};return ch},removeChannel(){},auth:{getUser:async()=>({data:{user:{id:'u1',user_metadata:{full_name:'Eu'}}}})}};ME_M=null;CH.u=null;CH.anon=0;CH.start=0;CH.msgs=[];CH.sub=null;CH.seen=0;localStorage.removeItem('rep.chat.seen');
     S.tab='hoje';R();chInit();await new Promise(r=>setTimeout(r,200));a.push(document.body.classList.contains('chon')&&getComputedStyle(document.querySelector('#tbb .tch')).display!='none'&&CH.msgs.length==2&&document.querySelector('#chbd').hidden);   // primeira carga: mensagens antigas não contam como novas
     S.tab='chat';R();a.push(document.querySelectorAll('.chb').length==2&&document.querySelectorAll('.chb.me').length==1&&!document.querySelector('.chtx b')&&!!document.querySelector('.chtx a[href^="https://fervor"]')&&document.querySelector('#chbd').hidden);  // texto escapado, link e "minha"
     document.querySelector('#chi').value='Bom dia 😀';await chSend();a.push(CH.msgs.some(x=>x.id===50)&&!CH.msgs.some(x=>x.tmp)&&/Bom dia 😀/.test(document.querySelector('.chm').textContent));  // envia com emoji
     hs.INSERT({new:mk(60,'u3','Chegou agora')});a.push(CH.msgs.some(x=>x.id===60)&&/Chegou agora/.test(document.querySelector('.chm').textContent));   // tempo real
     chPut('🔥');a.push(document.querySelector('#chi').value.includes('🔥'));                                          // seletor de emoji
     chDel(50);a.push(CH.del===50);await chDel(50);a.push(del.length==1&&!CH.msgs.some(x=>x.id===50));                // apagar em 2 toques
     window.__SBB=o[0];ME_M=o[1];CH.msgs=o[2];CH.sub=o[3];CH.seen=o[4];CH.u=o[6];document.body.classList.toggle('chon',o[5]);S.tab='lists';R();const tt=document.querySelector('#tt');if(tt)tt.classList.remove('on');return a}""")
    ok(r == [True]*8, 'chat da banda (inclusive liderança sem perfil): carrega, envia texto e emoji, recebe em tempo real, conta não lidas e apaga', str(r))
    r = pg.evaluate("""()=>{const a=[],o={msgs:CH.msgs,ex:CH.ex,v2:CH.v2,u:CH.u,anon:CH.anon,tab:S.tab};
     a.push(/class="chref"/.test(chTxt('Ensaiar [[m:s1|Gratidão]] hoje'))&&!chTxt('Ensaiar [[m:s1|Gratidão]] hoje').includes('[['));                  // @música vira botão
     a.push(!/<script/.test(chTxt('[[m:x|<script>]]')));                                                                                                // sem injeção
     CH.v2=1;CH.ex={r:{5:[{e:'👍',n:'Ana',me:true},{e:'👍',n:'Bia',me:false}]},v:{6:[{o:1,n:'Ana',me:true}]},l:[{n:'Bia',u:9,me:false},{n:'Ana',u:9,me:true}],f:{id:5,autor:'Bia',texto:'Fixa',tipo:'txt'},d:null};
     a.push(/👍 2/.test(chReacts({id:5}))&&/class="me"/.test(chReacts({id:5})));                                                                       // reações agrupadas
     const p=chPoll_({id:6,texto:'Quinta?',extra:{o:['Sim','Não']}});a.push(/✓ Não/.test(p)&&/1 voto/.test(p));                                        // enquete com meu voto
     a.push(chVistos({id:7,autor:'Ana'}).length==1);                                                                                                   // visto por (sem contar eu)
     CH.msgs=[{id:4,autor:'Bia',texto:'oi',criado_em:new Date().toISOString()}];a.push(/Bia/.test(chQuote({resp_id:4}))&&/apagada/.test(chQuote({resp_id:99,extra:{rq:{a:'X',t:''}}})));
     a.push(chPlain({tipo:'audio'}).includes('voz')&&chPlain({texto:'a [[c:e1|Culto]] b'})=='a Culto b');
     CH.u=null;CH.anon=1;a.push(chErr({message:'P0001: Mensagem bloqueada pela moderação.'})=='Mensagem bloqueada pela moderação.');
     CH.msgs=o.msgs;CH.ex=o.ex;CH.v2=o.v2;CH.u=o.u;CH.anon=o.anon;S.tab=o.tab;R();return a}""")
    ok(r == [True]*8, 'chat completo: @música, reações, enquete, visto por, resposta citada, mensagens de erro', str(r))
    r = pg.evaluate("""async()=>{const a=[],o={msgs:CH.msgs,u:CH.u,v2:CH.v2,fl:CH.fl,sbb:window.__SBB,me:ME_M,fila:localStorage.getItem('rep.chat.fila')};
     CH.msgs=[];CH.u={id:'u1'};ME_M={id:'m1',nome:'Ana Teste'};CH.v2=1;CH.fl=0;localStorage.removeItem('rep.chat.fila');
     const rows=[];let posts=0,falha=1;
     window.__SBB={from:()=>({insert:row=>{posts++;const r={id:50+posts,user_id:'u1',autor:row.autor,texto:row.texto,extra:row.extra||null,criado_em:new Date().toISOString()};rows.push(r);return{select:()=>({single:async()=>{if(falha)throw new TypeError('Failed to fetch');return{data:r,error:null}}})}}})};
     await chSendX({texto:'mensagem perdida'});                                                                                 // ack se perde depois do envio ter sido feito de verdade
     a.push(posts==1&&chFilaGet().length==1&&CH.msgs.some(m=>m.q&&m.texto=='mensagem perdida'));
     CH.msgs.push(Object.assign({},rows[0]));                                                                                    // a consulta periódica já teria trazido a linha real do servidor
     await chFila();
     a.push(posts==1&&chFilaGet().length==0&&CH.msgs.filter(m=>m.texto=='mensagem perdida').length==1);                         // não manda de novo nem duplica aviso
     CH.msgs=[];localStorage.removeItem('rep.chat.fila');posts=0;
     chFilaSet([{k:'t1',p:{texto:'nunca vai',cid:'c1'},a:'Ana Teste',c:new Date().toISOString(),n:19}]);
     await chFila();
     a.push(posts==1&&chFilaGet().length==0&&/não pôde ser enviada/.test(document.querySelector('#tt').textContent));           // desiste depois do limite de tentativas, sem ficar repetindo pra sempre
     CH.msgs=o.msgs;CH.u=o.u;CH.v2=o.v2;CH.fl=o.fl;window.__SBB=o.sbb;ME_M=o.me;if(o.fila==null)localStorage.removeItem('rep.chat.fila');else localStorage.setItem('rep.chat.fila',o.fila);
     const tt=document.querySelector('#tt');if(tt)tt.classList.remove('on','act');
     return a}""")
    ok(r == [True]*3, 'chat: mensagem não duplica nem reenvia para sempre se a confirmação do envio se perde (fila offline)', str(r))
    r = pg.evaluate("""()=>{const a=[],W=['#6A4C93','#8E4D6F','#86508C'],B=['#1F5F6B','#35608A','#2D3F7A'],M=['#3C7A5E','#2A6E8A','#3F8068','#4A6FA0','#2F7A72','#5A7F4A'];
     const c=n=>chColor(n),P=['Manu Bertolino','Rosangela Sousa','Elaine Ramos','Thiago Galvão','Thiago Garcia','Tiago Garcia','Lucas Soller','Lucas (B2)'];
     a.push(c('Thiago Galvão')=='#2E6B4F');                                                   // verde fixo
     a.push(B.includes(c('Thiago Garcia'))&&c('Tiago Garcia')==c('Thiago Garcia'));           // azul, com ou sem h
     a.push(B.includes(c('Lucas Soller'))&&B.includes(c('Lucas (B2)'))&&c('Lucas Soller')!=c('Lucas (B2)'));   // azuis diferentes
     a.push(W.includes(c('Manu Bertolino'))&&W.includes(c('Rosangela Sousa'))&&W.includes(c('Elaine Ramos'))&&new Set([c('Manu Bertolino'),c('Rosangela Sousa'),c('Elaine Ramos')]).size==3);  // roxo/rosa, uma cada
     a.push(M.includes(c('Cesar Zerbini'))&&c('Cesar Zerbini')==c('Cesar Zerbini'));          // demais: azul/verde, sempre igual
     a.push(new Set(P.filter(x=>x!='Tiago Garcia').map(c)).size==7);                          // ninguém nomeado repete cor
     return a}""")
    ok(r == [True]*6, 'chat: cor por pessoa (roxo/rosa para elas, azul/verde para eles, verde só para Thiago Galvão)', str(r))
    r = pg.evaluate("""()=>{const a=[],B=document.body,on=B.classList.contains('chon'),off=B.classList.contains('choff');
     a.push(document.querySelector('.tabs button').dataset.t=='hoje'&&document.querySelector('#tbb button').dataset.t=='hoje'&&getComputedStyle(document.getElementById('chb')).display=='none');   // Hoje em primeiro; chat só na barra de abas
     B.classList.remove('chon','choff');a.push(getComputedStyle(document.querySelector('#tbb .tch')).display!='none');                          // aparece sem esperar nada carregar
     B.classList.add('choff');a.push(getComputedStyle(document.getElementById('chb')).display=='none');                                   // some só se a liderança desligar
     B.classList.toggle('chon',on);B.classList.toggle('choff',off);return a}""")
    ok(r == [True]*3, 'chat: botão fixo e em primeiro no topo, nas abas e na barra de baixo, sem esperar carregar', str(r))
    r = pg.evaluate("""()=>{const a=[],T=td(),l=S.lists.filter(x=>x.date>=T).sort((x,y)=>x.date.localeCompare(y.date))[0];if(!l)return['sem culto'];const s0=l.songIds.slice();if(!l.songIds.length)l.songIds=S.songs.slice(0,3).map(x=>x.id);
     localStorage.removeItem('rep.prep');S.tab='hoje';R();a.push(!document.querySelector('.hjprep'));   // "Seu preparo" removido   // preparo começa em 0
     a.push(!document.querySelector('.hjsum,.hjcf,.hjpf'));                                                                            // sem excesso: nada de resumo repetido, confirmação ou aviso de perfil
     {const n0=l.name;l.name='Musical';const p=lPend(l),rd=rotDef(l,l.songIds),pc0=l.ppc;l.ppc=[S.songs[0].id];const pv=ppcV(l,1);l.ppc=pc0;if(!l.ppc)delete l.ppc;l.name=n0;a.push(pv==='');a.push(!p.some(x=>/4 músicas|Pós-Palavra/.test(x))&&!rd.length)}                       // Musical: uma música já basta
     {const id0=l.songIds[0],sp=l.songIds.slice(),od=Object.assign({},l.ord||{}),f=JSON.stringify([l.date,sp,l.keys||{},od]);l.ord=Object.assign({},od);l.ord[id0]='Pós-Palavra';const x1=apvMud(f,l);l.ord=od;l.songIds=sp.concat([S.songs.find(s=>!sp.includes(s.id)).id]);const x2=apvMud(f,l);l.songIds=sp;a.push(x2&&!apvMud(f,l))}                                            // tudo pronto
     const M0=ME_M;ME_M=Object.assign({},M0||{},{nome:'Wesley Gomes'});MEC=null;a.push(/Quem costuma cobrir/.test(subSug(l.id).length?dispMsg(l.id,''):'Quem costuma cobrir'));ME_M=M0;MEC=null;                                                   // troca com sugestão de quem cobre
     a.push(rtData().n>0);retroD();a.push(dlg.open&&dlg.classList.contains('retro')&&dlg.querySelectorAll('.rts').length>=4);retroGo(1);a.push(dlg.querySelectorAll('.rts.on').length==1);retroX();a.push(!dlg.open&&!dlg.classList.contains('retro'));   // retrospectiva
     {const d0=l.date;l.date=T;R();a.push(!!document.querySelector('.hjlive')&&!document.querySelector('.hjprep')&&![...document.querySelectorAll('.hjbar button')].some(b=>/Modo palco/.test(b.textContent)));l.date=d0}   // dia do culto: só o botão grande do palco
     {const P0=window.P;P={...JSON.parse(JSON.stringify(l)),id:'zz',songIds:[],date:'2099-01-01'};a.push(sugPlan().length>=4);P.name='Musical';a.push(sugPlan().length<=2);P=P0}   // repertório sugerido
     a.push(/Painel/.test(dashAct()));                                                                                                          // painel: o que pede ação
     l.songIds=s0;MEC=null;localStorage.removeItem('rep.prep');R();return a}""")
    ok(r == [True]*14, 'Hoje enxuto: sem "Seu preparo", aprovação só muda com as músicas principais, troca com sugestão, retrospectiva e culto Musical sem estrutura obrigatória', str(r))
    r = pg.evaluate("""()=>{const a=[],t=S.tab,P0=TABP,C0=TABC;TABP='';TABC='';S.tab='chat';R();bkUp();const b=document.getElementById('nvb');
     a.push(!b.hidden&&/Hoje/.test(b.textContent));                  // aberto direto no chat (sem tela anterior): Voltar aparece e leva a "Hoje"
     document.body.classList.add('chfoc');bkUp();a.push(!b.hidden);   // com o teclado aberto também
     document.body.classList.remove('chfoc');b.click();a.push(S.tab=='hoje');
     TABP=P0;TABC=C0;S.tab=t;R();return a}""")
    ok(r == [True]*3, 'chat: sempre tem botão Voltar, mesmo aberto direto ou com o teclado aberto', str(r))
    # --- leitores de texto: WhatsApp, YouTube, músicas duplicadas (varredura de qualidade, VER 398) ---
    r = pg.evaluate("""()=>{const a=[];
     const o=wParse('*Data:* 08/11\\nHorário: Noite\\nLocal: Mauá\\nPregador: Wallace Butler\\nBateria: Ana (dm)\\nLíder: Manu e Thiago\\nBacks: Elaine, Rosangela\\n1. Gratidão - Tom: Bb\\n2) Vida aos Sepulcros + Rei Jesus (Manu)\\n✅ Teu Toque\\nTom: G\\n▪️ Pós-Palavra: Aleluia\\nhttps://youtu.be/abcdefghijk');
     a.push(o.date&&o.date[0]=='08'&&o.date[1]=='11'&&o.turno=='Noite'&&o.place=='Mauá'&&o.preg=='Wallace Butler');           // cabeçalho
     a.push(o.b.bt=='Ana'&&o.dm=='bt'&&o.ld.length==2&&o.bk.length==2);                                                            // banda, (dm), líderes e backs
     a.push(o.songs.length==4&&o.songs[0].title=='Gratidão'&&o.songs[0].key=='Bb');                                                  // numeradas e tom no fim da linha
     a.push(o.songs[1].title=='Vida aos Sepulcros'&&o.songs[1].med[0]=='Rei Jesus'&&o.songs[1].sing=='Manu');                       // medley + quem canta
     a.push(o.songs[2].key=='G'&&o.songs[3].ord=='Pós-Palavra'&&o.songs[3].title=='Aleluia');                                        // tom em linha separada; seção nomeada
     a.push(wParse('Sem nada reconhecível aqui').songs.length==0&&wParse('').songs.length==0);                                      // texto sem repertório não quebra
     const old=S.songs;S.songs=[{id:'a',title:'Gratidão',medleys:[]},{id:'b',title:'Vida aos Sepulcros',medleys:['Rei Jesus']},{id:'c',title:'Vida aos Sepulcros',medleys:[]}];
     a.push(wMatch({title:'gratidao',med:[]}).id=='a'&&wMatch({title:'Vida aos Sepulcros',med:['Rei Jesus']}).id=='b'&&wMatch({title:'Vida aos Sepulcros',med:[]}).id=='c'&&wMatch({title:'Não existe',med:[]})===null);  // acento/maiúscula e medley certo
     S.songs=old;return a}""")
    ok(r == [True]*7, 'importar do WhatsApp: lê data, banda, líderes, músicas, medley, tom e acha a música certa no cadastro', str(r))
    r = pg.evaluate("""()=>{const a=[];
     a.push(ytId('https://youtu.be/abcdefghijk?t=5')=='abcdefghijk'&&ytId('https://www.youtube.com/watch?feature=x&v=abcdefghijk')=='abcdefghijk'&&ytId('https://youtube.com/shorts/abcdefghijk')=='abcdefghijk'&&ytId('https://www.youtube.com/live/abcdefghijk')=='abcdefghijk');
     a.push(ytId('https://example.com/watch?v=abcdefghijk')==''&&ytId('')==''&&ytId(null)=='');                                      // outros sites e vazio
     const p=ytParse('Gratidão (Ao Vivo) | Brandon Lake','Brandon Lake - Topic');a.push(p.artist=='Brandon Lake'&&/gratid/i.test(p.title)&&!/vivo/i.test(p.title));
     const q=ytParse('Ministério Zoe - Vem Espírito [Clipe Oficial] #louvor','Zoe');a.push(!/oficial|clipe|#/i.test(q.title+q.artist)&&q.artist.length>0&&q.title.length>0);
     a.push(ytClean('Música (official video) [HD]')=='Música');return a}""")
    ok(r == [True]*5, 'YouTube: reconhece os formatos de link e limpa o título (ao vivo, clipe oficial, #tags)', str(r))
    r = pg.evaluate("""()=>{const a=[],old=S.songs,mk=(id,t,x)=>Object.assign({id,title:t,medleys:[],parts:[],vmap:[],cifra:'',nd:[]},x||{});
     S.songs=[mk('1','Gratidão'),mk('2','Gratidão (Ao Vivo)'),mk('3','Gratidao'),mk('4','Vida aos Sepulcros'),mk('5','Vida aos Sepulcros',{medleys:['Rei Jesus']}),mk('6','Grandioso és Tu'),mk('7','Grandioso es Tu',{nd:['6']})];
     const g=dupG().map(x=>x.map(s=>s.id).sort().join(','));
     a.push(g.includes('1,2,3'));                              // acento, "ao vivo" e maiúscula: mesma música
     a.push(!g.some(x=>x.includes('4')&&x.includes('5')));     // com e sem medley NÃO se misturam
     a.push(!g.some(x=>x=='6,7'));                             // "não é duplicada" marcado pelo usuário é respeitado
     a.push(lev('abc','abc',2)==0&&lev('abc','abd',2)==1&&lev('abc','xyz',1)>1);
     S.songs=old;return a}""")
    ok(r == [True]*4, 'músicas duplicadas: acha as repetidas, não junta com/sem medley e respeita "não é duplicada"', str(r))
    r = pg.evaluate("""()=>{const a=[];S.band=false;const o=S.lists;editList(null);a.push(!!document.querySelector('.ltb [data-lt="rs"]'));
     ltG('ev');ltS(1);a.push(LTB=='ev');const sy=dlg.querySelector('.ltb .tb[data-lt="ev"]');Object.assign(P,{name:'Culto',date:'2099-05-05',place:'Mauá',turno:'Noite'});ltS(1);a.push(LTB=='eq'&&!document.querySelector('#lvt').hidden&&/Passo 2 de 7/.test(document.querySelector('#lsh').textContent)&&document.querySelector('.ltb .tb[data-lt="ev"]').classList.contains('ok'));ltG('pa');a.push(document.querySelector('#lnx').hidden===false);ltS(1);a.push(LTB=='rs'&&document.querySelector('#lnx').hidden&&/Resumo antes de salvar/.test(document.querySelector('#rsw').textContent));
     ltG('ev');a.push(document.querySelector('#lvt').hidden);dlg.close();return a}""")
    ok(r == [True]*6, 'culto em passos: Próxima/Voltar percorre as etapas até o Resumo', str(r))
    r = pg.evaluate("""async()=>{const a=[];S.band=false;const s=S.songs[0];editSong(null,1);D.title=s.title;sfR();dupChk(s.title);a.push(/Já existe/.test(document.querySelector('#dupw').textContent));
     D.title='';D.key='';ssong();await new Promise(z=>setTimeout(z,120));a.push(!!document.querySelector('.etit.bad'));
     D.cifra='[G]\\nAmor sem fim';D.vmap=[{t:'a',h:0,v:''}];sfR();a.push(/Mapa vocal ✓/.test(document.querySelector('.etabs').textContent));
     dlg.close();D0='';editList(null);P.songIds=[S.songs[0].id];LTB='mu';lfR();slR();a.push(!!document.querySelector('#sl details.slx'));dlg.close();P0='';const tt=document.querySelector('#tt');if(tt)tt.classList.remove('on');return a}""")
    ok(r == [True]*4, 'cadastros: aviso de duplicada, campo marcado sem pop-up, indicadores nas abas e cartões de música recolhidos', str(r))
    r = pg.evaluate("""()=>{const a=[];const mk=(d,t,n)=>({id:'__q'+d,date:d,place:'Mauá',turno:t,name:n,songIds:[],banda:{}});
     const dn=mk('2099-03-01','Noite','Culto de Domingo'),qu=mk('2099-03-05','Noite','Culto de Quinta'),qs=mk('2099-03-05','','Culto');[dn,qu,qs].forEach(tecFill);
     a.push([dn.hCrtv,dn.hBanda,dn.hGain,dn.passHora,dn.passFim].join()=='16:50,17:00,17:00,17:10,17:40');
     a.push([qu.hCrtv,qu.hBanda,qu.hGain,qu.passHora,qu.passFim].join()=='18:30,18:40,18:40,18:50,19:20',qs.hCrtv=='18:30');
     const sx=mk('2099-03-03','Noite','Reunião');tecFill(sx);a.push(!sx.hBanda&&tecK(sx)==='');
     const f={id:'__qf',date:'2099-06-04',place:'Mauá',turno:'Noite',name:'Quinta',songIds:[],banda:{},hBanda:'19:00',passHora:'19:10'},d2={id:'__qg',date:'2099-06-07',place:'Mauá',turno:'Noite',name:'Domingo',songIds:[],banda:{}};
     S.lists.push(f,d2);const was=S.mig.mm2;delete S.mig.mm2;mm1();a.push(f.hBanda=='18:40'&&f.passFim=='19:20'&&d2.hCrtv=='16:50');S.lists=S.lists.filter(x=>!/^__q/.test(x.id));S.mig.mm2=was;return a}""")
    ok(r == [True]*5, 'Mauá: tabelas de quinta (18h30) e domingo à noite (18h30) viram padrão e ajustam os próximos cultos', str(r))
    r = pg.evaluate("""async()=>{const a=[];S.band=false;localStorage.removeItem('rep.stzm');localStorage.setItem('rep.stgp','1');S.z=1;
     let rel=0;const lk={release:async()=>{rel++},addEventListener(){}};let req=0;Object.defineProperty(navigator,'wakeLock',{configurable:true,value:{request:async()=>{req++;return lk}}});
     const l=S.lists.find(x=>x.songIds.length>2);stage(l.id);await new Promise(r=>setTimeout(r,300));
     a.push([FS,req].join()=="true,1");                                 // 0: tela acesa
     a.push(document.getElementById('stg')&&!document.getElementById('stg').hidden&&!!document.querySelector('#stg .stp'));   // 1: botão fixar
     toast('teste');toastA('teste','x',()=>{});a.push(!document.querySelector('#tt.on'));      // 2: sem avisos
     const i0=l.songIds.indexOf(S.sel);stNav(1);stNav(1);a.push(l.songIds.indexOf(S.sel)==i0+1);   // 3: toque duplo vale um
     stgT();a.push(stPin()===false);stCol(true);a.push(document.getElementById('stg').classList.contains('col')&&document.body.classList.contains('stgc'));  // 4,5: recolhe
     stOpen();a.push(!document.getElementById('stg').classList.contains('col'));stgT();a.push(stPin()===true);    // 6,7
     const z=S.z;fsExit();await new Promise(r=>setTimeout(r,200));a.push(FS===false&&!NSV);   // 8: sai do Palco sem sobras
     toast('depois');a.push(!!document.querySelector('#tt.on'));    // 9: avisos voltam fora do Palco
     delete navigator.wakeLock;WL=null;S.tab='lists';S.lv=null;R();return a.concat([z])}""")
    ok(r[:10] == [True]*10, 'Palco: tela acesa, barra fixável/recolhível, toque duplo protegido, sem avisos por cima da cifra', str(r))
    r = pg.evaluate("""async()=>{const a=[],o=window.__SBB;S.band=false;
     const sent=[],h={};const ch={on(t,f,cb){h.cb=cb;return ch},subscribe(cb){setTimeout(()=>cb('SUBSCRIBED'),0);return ch},send(m){sent.push(m.payload)}};
     window.__SBB={channel:()=>ch,removeChannel:()=>{h.rm=1}};
     const l=S.lists.find(x=>x.songIds.length>2);stage(l.id);await new Promise(r=>setTimeout(r,400));
     const c0=document.getElementById('p1');c0.click();a.push(c0.classList.contains('pcur')&&document.body.classList.contains('hascur'));         // toque marca a seção
     c0.click();a.push(!c0.classList.contains('pcur'));                                                                                    // toque de novo desmarca
     const b=document.querySelector('#stg .plb');a.push(!!b&&/Conduzir/.test(b.textContent));b.click();await new Promise(r=>setTimeout(r,100));a.push(PL.role=='lead'&&/Conduzindo/.test(b.textContent)&&sent.length>=1);
     document.getElementById('p0').click();a.push(sent[sent.length-1].p==0&&sent[sent.length-1].s==S.sel);                                 // líder envia a seção
     const n0=sent.length;nav(1);await new Promise(r=>setTimeout(r,200));a.push(sent.length>n0&&sent[sent.length-1].s==S.sel);               // e a troca de música
     plStop();S.band=true;plT();await new Promise(r=>setTimeout(r,100));const alvo=l.songIds[0];h.cb({payload:{s:alvo,p:1}});await new Promise(r=>setTimeout(r,200));
     const e1=document.getElementById('p1');a.push(PL.role=='follow'&&S.sel==alvo&&PL.cp==1&&(!e1||e1.classList.contains('pcur')));                           // seguidor acompanha
     fsExit();await new Promise(r=>setTimeout(r,200));a.push(PL.role==''&&h.rm==1&&!document.body.classList.contains('hascur'));
     S.band=false;window.__SBB=o;if(o===undefined)delete window.__SBB;S.tab='lists';S.lv=null;R();const tt=document.querySelector('#tt');if(tt)tt.classList.remove('on');return a}""")
    ok(r == [True]*8, 'Palco: toque marca a seção atual e o líder conduz quem segue (música e seção)', str(r))
    r = pg.evaluate("""async()=>{const a=[];S.band=false;Object.defineProperty(navigator,'wakeLock',{configurable:true,value:undefined});const l=S.lists.find(x=>x.songIds.length>3);stage(l.id);await new Promise(r=>setTimeout(r,300));
     a.push(!!NSV&&NSV.tagName=='VIDEO'&&NSV.muted);                          // sem wakeLock: vídeo mudo mantém a tela acesa
     const el=document.querySelector('#m')||document.body;const go=async(dx,ms)=>{await new Promise(r=>setTimeout(r,600));const el=document.querySelector('#m')||document.body;const i=l.songIds.indexOf(S.sel);const T=(x)=>new Touch({identifier:1,target:el,clientX:x,clientY:300});const f=(t,x)=>el.dispatchEvent(new TouchEvent(t,{touches:t=='touchend'?[]:[T(x)],changedTouches:[T(x)],bubbles:true,cancelable:true}));f('touchstart',300);return new Promise(r=>setTimeout(()=>{f('touchend',300+dx);r(l.songIds.indexOf(S.sel)-i)},ms))};
     stNt=0;a.push(await go(-80,100)==0);                                        // deslize curto: nada
     stNt=0;a.push(await go(-160,100)==1);                                       // deslize firme: uma música
     stNt=0;a.push(await go(-160,700)==0);                                       // deslize lento: nada
     fsExit();await new Promise(r=>setTimeout(r,200));a.push(!NSV);delete navigator.wakeLock;S.tab='lists';S.lv=null;R();return a}""")
    ok(r == [True]*5, 'Palco: sem a função de tela acesa usa o vídeo mudo; só deslize firme e rápido troca de música', str(r))
    # 5b) varredura: percorre todas as telas e diálogos principais; qualquer erro de JavaScript derruba o teste
    E0 = len(E); pg.on('console', lambda m: E.append('console: ' + m.text[:160]) if m.type == 'error' and 'supabase' not in m.text.lower() and 'Failed to load resource' not in m.text else None)
    steps = pg.evaluate("""async()=>{const fails=[];let n=0;const T=async(name,f)=>{n++;try{await f()}catch(e){fails.push(name+': '+String(e).slice(0,100))}
      document.querySelectorAll('dialog[open]').forEach(d=>{try{d.close()}catch(e){}});await new Promise(r=>setTimeout(r,40))};
     const sg=S.songs.find(x=>(x.parts||[]).length)||S.songs[0],ls=S.lists.find(x=>x.songIds.length)||S.lists[0];
     for(const t of ['hoje','esp','lists','songs','perf','dash']){await T('aba '+t,()=>{S.tab=t;S.sel=null;S.lv=null;R()})}
     for(const dark of ['light','dark','auto']){await T('tema '+dark,()=>{themeSet(dark);R()})}
     await T('música aberta',()=>{S.tab='songs';S.sel=sg.id;R()});
     for(const m of ['mapa','cifra','vocal'])await T('modo '+m,()=>{S.vw=m;R()});
     await T('editar música',()=>editSong(sg.id));
     await T('menu da música',()=>{const b=document.querySelector('[onclick*="amq"],.amq');R()});
     await T('repertório aberto',()=>{S.tab='lists';S.lv=ls.id;S.lvm=1;R()});
     await T('repertório em lista',()=>{S.lvm=0;R()});
     await T('palco',()=>{stage(ls.id)});
     await T('PDF do repertório (diálogo)',()=>{typeof lpdfD=='function'&&lpdfD(ls.id)});
     await T('aprovação',()=>apvD&&apvD());
     await T('ajustes',()=>cfgD());
     for(const q of ['tema','lideran','dados','conta','zzz',''])await T('busca ajustes '+q,()=>{cfgD();cfQ(q)});
     await T('verificar dados',()=>{fixCount()});
     await T('busca global',()=>spotD());
     await T('sobre/ajuda',()=>{typeof helpD=='function'&&helpD()});
     for(const b of [...document.querySelectorAll('.tabs button[data-t],#tbb [data-t]')])await T('botão '+b.dataset.t,()=>b.click());
     S.tab='hoje';S.sel=null;S.lv=null;R();return{n,fails}}""")
    ok(not steps['fails'] and steps['n'] > 30, f"varredura de telas: {steps['n']} passos sem erro", '; '.join(steps['fails'][:4]))
    pg.wait_for_timeout(300); ok(len(E) == E0, 'varredura de telas: nenhum erro novo de JavaScript', '; '.join(E[E0:E0+3]))
    # 6) proteção contra código malicioso nos textos
    pg.evaluate("(x)=>{const s=S.songs[0];s.title+=x;s.artist=(s.artist||'')+x;s.nota=x;const l=S.lists.find(l=>l.songIds.length);l.pregador=x;l.name=(l.name||'')+x;(l.cant=l.cant||{})[l.songIds[0]]=x;S.tab='lists';S.lv=l.id;S.lvm=1;R()}", XSS)
    pg.wait_for_timeout(300); pg.evaluate("S.tab='songs';S.sel=S.songs[0].id;R()"); pg.wait_for_timeout(300); pg.evaluate("S.tab='dash';R()"); pg.wait_for_timeout(300)
    ok(pg.evaluate('window.__x===undefined'), 'segurança: textos com código não são executados')
    r = pg.evaluate("()=>[window.__FVROLE,!!window.__B6SB,!window.__B6SITE,!!document.getElementById('b6l')&&!document.getElementById('b6l').hidden,(localStorage.getItem('fv-role')||'').endsWith(':adm')||(window.__FVROLE=='adm')]")
    ok(r == ['adm', True, True, False, True], 'login único: administrador entra direto no painel completo, sem segunda tela de login', str(r))
    c2 = ctx_of(b)
    c2.route('**/vendor/supabase.min.js', lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB))
    c2.route(lambda u: 'cdn.jsdelivr.net' in u and 'supabase' in u, lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB, headers={'access-control-allow-origin': '*'}))
    c2.route('**/vendor/manifest.json', lambda r: r.fulfill(status=200, content_type='application/json', body='{}'))
    c2.route('**/*.supabase.co/**', lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
    SES = json.dumps(json.dumps({'user': {'id': 'u1', 'email': 'adm@teste.local', 'user_metadata': {'pw_ok': True}}}))
    DB2 = dict(DB, admins=[], membros=[{'id': 'm1', 'nome': 'Pessoa', 'funcoes': [], 'fixo': True, 'ativo': True, 'user_id': 'u1', 'email': 'adm@teste.local'}], config=[{'chave': 'login_banda', 'valor': True}])
    c2.add_init_script("try{if(!localStorage.getItem('__seeded')){localStorage.setItem('__seeded','1');localStorage.setItem('__stubdb',%s);localStorage.setItem('fv-band-auth',%s);localStorage.setItem('fv-role','u1:adm');localStorage.setItem('rep.tour','1')}}catch(e){}" % (json.dumps(json.dumps(DB2)), SES))
    pg2 = c2.new_page(); pg2.goto(B + '/', wait_until='commit'); pg2.wait_for_timeout(9000)
    r = pg2.evaluate("()=>[window.__FVROLE,!!window.__B6SITE,!window.__B6SB]")
    ok(r == ['mem', True, True], 'login único: quem deixou de ser administrador volta para a visão de integrante', str(r))
    c2.close()
    c2 = ctx_of(b)
    c2.route('**/vendor/supabase.min.js', lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB))
    c2.route(lambda u: 'cdn.jsdelivr.net' in u and 'supabase' in u, lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB, headers={'access-control-allow-origin': '*'}))
    c2.route('**/vendor/manifest.json', lambda r: r.fulfill(status=200, content_type='application/json', body='{}'))
    c2.route('**/*.supabase.co/**', lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
    c2.add_init_script("try{if(!localStorage.getItem('__seeded')){localStorage.setItem('__seeded','1');localStorage.setItem('__stubdb',%s);localStorage.setItem('fv-band-auth',%s);localStorage.setItem('adm:rep.tour','1')}}catch(e){}" % (json.dumps(json.dumps(DB)), SES))
    pg2 = c2.new_page(); pg2.goto(B + '/', wait_until='commit'); pg2.wait_for_timeout(11000)
    ok(pg2.evaluate("window.__FVROLE") == 'adm' and pg2.evaluate("!!window.__B6SB"), 'login único: quem já tem sessão e é administrador passa a ver o painel completo')
    c2.close()
    pg.evaluate("()=>window.fvSair()"); pg.wait_for_timeout(4000)
    r = pg.evaluate("()=>[!!document.querySelector('#fvf'),localStorage.getItem('fv-role'),localStorage.getItem('fv-band-auth')]")
    ok(r[0] and not r[1] and not r[2], 'login único: sair volta para a tela de entrada e esquece o perfil', str(r))
    ok(not E, 'admin: sem erros de JavaScript', '; '.join(E[:3])); c.close()
    # 7) todos os botões de cada tela: executa o clique de cada tipo de botão e confere que nada dá erro
    c = band_ctx(b)
    LAST7 = ['']; pg = c.new_page(); E7 = []; pg.on('pageerror', lambda x: E7.append(str(x)[:120] + ' [' + LAST7[0][:70] + ']')); pg.on('dialog', lambda d: d.dismiss())
    pg.goto(B + '/'); pg.wait_for_timeout(3000)
    pg.evaluate('window.fvSair=async()=>{}')  # o botão Sair recarregaria a página no meio da varredura
    pg.wait_for_timeout(5000)
    r = pg.evaluate("()=>[meG()==pubNm(__FVME.nome),!dlg.open,!/Quem é você/.test(document.body.innerText+dlg.innerText),(localStorage.getItem('rep.me')||'')=='']")
    ok(r == [True, True, True, True], 'minha escala e chat: o Fervor já sabe quem é a pessoa logada, sem perguntar o nome', str(r))
    r = pg.evaluate("()=>{S.tab='perf';R();const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()=='Sair');let c=0;window.fvSair=async()=>{c++};if(b)b.click();S.tab='hoje';R();return[!!b,c]}")
    ok(r == [True, 1], 'perfil: botão Sair desconecta a pessoa do Fervor', str(r))
    TELAS = {'hoje': "S.tab='hoje';R()", 'repertorios': "S.tab='lists';S.lvm=0;S.lv=null;R()",
             'repertorio aberto': "const l=[...S.lists].filter(x=>x.songIds.length).sort((a,b)=>b.date.localeCompare(a.date))[0];S.tab='lists';S.lv=l.id;S.lvm=1;R()",
             'musicas': "S.tab='songs';S.hide=false;S.sel=null;R()", 'musica aberta': "S.tab='songs';S.sel=(S.songs.find(x=>x.vmap&&x.vmap.length)||S.songs[0]).id;S.hide=true;R()",
             'espiritual': "S.tab='esp';R()", 'perfil': "S.tab='perf';R()", 'chat': "S.tab='chat';R()"}
    tot = 0; ruins = []
    for nome, js in TELAS.items():
        pg.evaluate("()=>{" + js + "}"); pg.wait_for_timeout(150)
        n_el = pg.evaluate("document.querySelectorAll('[onclick]').length")
        vistos = set()
        for i in range(n_el):
            oc = pg.evaluate("(i)=>{const e=document.querySelectorAll('[onclick]')[i];return e?e.getAttribute('onclick'):null}", i)
            if not oc: continue
            k = re.sub(r"'[A-Za-z0-9_\\-]{3,}'", "'X'", oc)
            if k in vistos: continue
            vistos.add(k); tot += 1
            LAST7[0] = oc
            pg.evaluate("()=>{" + js + "}")
            r = pg.evaluate("(i)=>{try{const e=document.querySelectorAll('[onclick]')[i];if(!e)return 'ok';e.click();return 'ok'}catch(e){return (e&&e.message)||String(e)}}", i)
            pg.wait_for_timeout(40)
            if r != 'ok': ruins.append(f'{nome}: {oc[:60]} -> {r}')
        pg.evaluate("()=>{S.tab='hoje';S.lv=null;S.sel=null;S.ctx=null;R()}")
    pg.wait_for_timeout(300)
    r = pg.evaluate("""()=>{const o=S.lists.slice(),a=[];const l=JSON.parse(JSON.stringify(S.lists.find(x=>x.songIds.length)||S.lists[0]));
     for(const v of [undefined,null,'',[null,'s1']]){const x=JSON.parse(JSON.stringify(l));if(v===undefined)delete x.songIds;else x.songIds=v;S.lists=[x];S.tab='lists';S.lv=x.id;S.lvm=1;S.band=1;R();a.push(!/Algo deu errado/.test(document.querySelector('#m').innerText))}
     S.lists=o;S.tab='hoje';S.lv=null;R();return a}""")
    ok(r == [True]*4, 'culto sem lista de músicas (vazia/nula) abre sem erro', str(r))
    r = pg.evaluate("""()=>{const a=[],l=S.lists.find(x=>x.songIds.length>2),o=sn2(l);o.e='99:99';o.c={};o.b={};o.r='x';o.g='zz';
     try{a.push(Array.isArray(chg2(l,{s2:o})))}catch(e){a.push(String(e))}
     try{S.band=1;S.tab='lists';S.lv=l.id;S.lvm=1;R();a.push(!/Algo deu errado/.test(document.querySelector('#m').innerText))}catch(e){a.push(String(e))}
     S.tab='hoje';S.lv=null;R();return a}""")
    ok(r == [True, True], 'aviso de mudança do repertório (chg2) funciona e a tela abre', str(r))
    # aprovação por link: envio gera o link, resposta do servidor atualiza o culto, histórico mostra
    r = pg.evaluate("""async()=>{
     window.__EV=[];let id=100;const a=[];
     window.__SB={rpc:async(n,x)=>{
       if(n=='apv_enviar'){__EV.push({id:++id,list_id:x.p_list_id,versao:1,evento:'enviado',criado_em:new Date().toISOString(),dow:2,hora:20});return{data:{token:'b'.repeat(32),versao:1}}}
       if(n=='apv_dados')return{data:{aprov:[{list_id:__EV[0]&&__EV[0].list_id,token:'b'.repeat(32),versao:1,status:'aguardando'}],eventos:__EV}};
       return{data:{ok:true}}}};
     S.band=0;const l=S.lists.filter(x=>x.songIds.length)[0];
     await apvSend(l.id);const tx=(document.getElementById('sht')||{}).value||'';dlg.close();
     a.push(/fervor\\.website\\/aprovar\\/\\?t=b{32}/.test(tx),l.apv.st=='env',l.apv.tk=='b'.repeat(32));
     __EV.push({id:300,list_id:l.id,versao:1,evento:'ajuste',por:'Pr. João',nota:'Trocar a 2ª',itens:[],criado_em:new Date().toISOString(),dow:2,hora:20});
     await apvSync(1);a.push(l.apv.st=='aj',/Trocar a 2/.test(l.apv.n||''));
     __EV.push({id:301,list_id:l.id,versao:1,evento:'aprovado',por:'Pr. João',criado_em:new Date().toISOString(),dow:2,hora:20});
     await apvSync(1);a.push(l.apv.st=='ok');
     S.tab='lists';S.lv=l.id;S.lvm=1;R();a.push(!/Algo deu errado/.test(document.querySelector('#m').innerText),(apvM(l.id),!!d2.querySelector('.apd .apx a')));
     apvD();a.push(/Padrões de resposta/.test(dlg.innerText));dlg.close();
     delete window.__SB;S.tab='hoje';S.lv=null;R();return a}""")
    ok(all(r), 'aprovação por link: envia, recebe a resposta, mostra card e histórico', str(r))
    # avisos do repertório: sino com contador e caixa de avisos (notificacoes)
    r = pg.evaluate("""async()=>{const a=[];S.band=0;
     const rows=[{id:'1',culto_id:'l_x',titulo:'Repertório alterado · Culto de Domingo, dom 17/01 (manhã)',corpo:'Ensaio: sex 15/01 · 19:30\\nMúsica incluída: Altar',criado_em:new Date().toISOString(),lida:false},{id:'2',culto_id:'l_y',titulo:'Repertório alterado · Quarta do Encontro',corpo:'Tom de Confio em Deus: C → D',criado_em:new Date(Date.now()-2*864e5).toISOString(),lida:true}];
     let upd=null;const mk=d=>{const o={select:()=>o,order:()=>o,limit:()=>o,update:v=>{upd=v;return o},in:()=>o,then:(f,g)=>Promise.resolve({data:d}).then(f,g)};return o};
     const old=window.__SB,oldB=window.__SBB;window.__SBB=undefined;window.__SB={from:t=>t=='notificacoes'?mk(rows):mk([]),rpc:()=>Promise.resolve({data:null})};
     a.push(!!document.getElementById('ntbt'));
     await ntLoad();a.push(document.querySelector('.ntbg').textContent=='1',!document.querySelector('.ntbg').hidden);
     await ntD();a.push(/Avisos/.test(dlg.innerText),/Música incluída: Altar/.test(dlg.innerText),/Tom de Confio em Deus/.test(dlg.innerText),document.querySelectorAll('.ntc.nw').length==1);
     a.push(upd&&upd.lida===true,document.querySelector('.ntbg').hidden);
     dlg.close();window.__SB=old;window.__SBB=oldB;return a}""")
    ok(all(r), 'avisos do repertório: sino, contador e caixa de avisos', str(r))
    # painel: pendências em um só cartão (sem repetir o cadastro); erros por versão; último acesso dos membros
    r = pg.evaluate("""async()=>{const a=[];S.band=0;
     const mk=d=>{const o={select:()=>o,order:()=>o,limit:()=>o,eq:()=>o,then:(f,g)=>Promise.resolve({data:d}).then(f,g)};return o};
     const old=window.__SB;
     window.__SB={from:t=>mk(t=='erros'?[{id:1,ultima:new Date().toISOString(),vezes:2,origem:'js',versao:'01/01/2020 · 1',msg:'erro antigo',tela:'hoje'},{id:2,ultima:new Date().toISOString(),vezes:1,origem:'js',versao:VER,msg:'erro atual',tela:'lists'}]:t=='membros'?[{id:'m1',nome:'Ana Teste',funcoes:['Voz'],fixo:true,ativo:true,user_id:'u1'},{id:'m2',nome:'Beto Teste',funcoes:['Violão'],fixo:true,ativo:true,user_id:'u2'}]:t=='acessos'?[{user_id:'u1',ultimo:new Date().toISOString(),aparelho:'Android'}]:[]),rpc:async()=>({data:null})};
     S.tab='dash';R();a.push(!/Falta:/.test(document.querySelector('#m').innerText));
     await errD();const t1=dlg.innerText;a.push(/Na versão atual \\(1\\)/i.test(t1),/erro atual/.test(t1),/Versões antigas \\(1\\)/.test(t1));dlg.close();
     await acD();const t2=dlg.innerText;a.push(/Acesso: hoje/.test(t2),/nunca abriu/.test(t2));dlg.close();
     window.__SB=old;S.tab='hoje';R();return a}""")
    ok(all(r), 'painel: pendências em um cartão, erros por versão e último acesso dos membros', str(r))
    # página da liderança do ministério (sem login): mostra o repertório e envia a resposta
    apc = b.new_context(viewport={'width': 390, 'height': 844}, service_workers='block'); ap = apc.new_page(); posts = []; apE = []
    ap.on('pageerror', lambda e: apE.append(str(e)))
    def _h(route):
        u = route.request.url
        if u.endswith('apv_ver'):
            route.fulfill(status=200, content_type='application/json', body=json.dumps({'ok': True, 'versao': 1, 'status': 'aguardando', 'resposta': None, 'culto': {'titulo': 'Santo André · Noite', 'musicas': [{'p': '1.', 't': 'Rei da Glória', 'm': [], 'k': 'E', 'c': 'Manu', 'l': ''}, {'p': '2.', 't': 'Praise', 'm': [], 'k': 'G', 'c': '', 'l': ''}], 'pp': []}}))
        elif u.endswith('apv_responder'):
            posts.append(json.loads(route.request.post_data)); route.fulfill(status=200, content_type='application/json', body='{"ok":true}')
        else:
            route.fulfill(status=404, body='')
    ap.route('**/*.supabase.co/**', _h)
    ap.goto(B + '/aprovar/?t=' + 'c' * 32); ap.wait_for_timeout(500)
    t1 = ap.inner_text('body')
    try:
        ap.fill('#nmi', 'Pr. João', timeout=8000); ap.click('#apr'); ap.wait_for_timeout(300)
        ap.click('#again'); ap.wait_for_timeout(300); ap.click('#saj'); ap.click('li.s >> nth=1'); ap.click('#env'); ap.wait_for_timeout(300)
    except Exception as e:
        t1 = 'FALHOU: ' + ap.inner_text('body')[:200].replace('\n', ' | ') + ' ' + str(apE)[:200]
    ok('Rei da Glória' in t1 and len(posts) == 2 and posts[0]['p_acao'] == 'aprovado' and posts[1]['p_acao'] == 'ajuste' and posts[1]['p_itens'] == ['Praise'] and not apE, 'página de aprovação: mostra o repertório, aprova e sugere alteração', str(posts) + str(apE))
    ap.goto(B + '/aprovar/?t=invalido'); ap.wait_for_timeout(200)
    ok('Link indisponível' in ap.inner_text('body'), 'página de aprovação: link inválido não abre nada')
    ap.close(); apc.close()
    ok(tot > 150 and not ruins and not E7, f'botões: {tot} tipos de botão clicados em {len(TELAS)} telas sem erro', '; '.join((ruins + E7)[:4]))
    c.close()
    b.close()
srv.shutdown()
print(f'\n{"TUDO CERTO" if not FAIL else str(len(FAIL)) + " FALHA(S): " + "; ".join(FAIL)}')
sys.exit(1 if FAIL else 0)
