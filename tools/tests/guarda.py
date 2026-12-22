#!/usr/bin/env python3
# Prova de que nada se perde no aparelho: memória cheia, sem internet, fechar na hora, conflito e cópia velha.
# Uso: python3 guarda.py            (também é chamado por run.py)
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))

CHEIA = "(()=>{const L=window.localStorage,o=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if((L.getItem('__cheia')||sessionStorage.getItem('__cheia'))&&/rep\\.v1$/.test(k)){const e=new Error('cheio');e.name='QuotaExceededError';throw e}return o.call(this,k,v)}})();"
OFF = "(()=>{window.__off=()=>{const f=DBX.doc.bind(DBX);DBX.doc=id=>{const d=f(id);return Object.assign(Object.create(d),{get:async()=>{throw new Error('sem rede')},set:async()=>{throw new Error('sem rede')},delete:async()=>{throw new Error('sem rede')}})}}})();"

def rodar(b, B, ctx_of, STUB, PUB, ok):
    # base pequena: o servidor falso regrava tudo a cada envio, e aqui são muitos envios
    P = {k: json.loads(v['j']) for k, v in PUB.items()}
    ls = [(k, o) for k, o in P.items() if k.startswith('l_') and len(o.get('songIds') or []) > 2][:3]
    ids = {'s_' + i for _, o in ls for i in o['songIds']}
    lists = [{'id': k, 'j': v['j']} for k, v in PUB.items() if k in ids or k in {x for x, _ in ls}]
    DB = {'users': [{'id': 'u1', 'email': 'adm@teste.local', 'password': 'senha123', 'meta': {'pw_ok': True}}], 'admins': [{'user_id': 'u1', 'email': 'adm@teste.local'}],
          'membros': [], 'config': [], 'disponibilidade': [], 'team': [dict(x, u=1) for x in lists], 'pub': lists}
    def abre(cheia, extra=''):
        c = ctx_of(b)
        c.route('**/vendor/supabase.min.js', lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB))
        c.route('**/vendor/manifest.json', lambda r: r.fulfill(status=200, content_type='application/json', body='{}'))
        c.route('**/*.supabase.co/**', lambda r: r.fulfill(status=200, content_type='application/json', body='[]'))
        c.add_init_script("if(!localStorage.getItem('__seeded')){localStorage.setItem('__seeded','1');localStorage.setItem('__stubdb',%s);localStorage.setItem('adm:rep.tour','1')%s}" % (json.dumps(json.dumps(DB)), ";localStorage.setItem('__cheia','1')" if cheia else ''))
        if extra: c.add_init_script(extra)
        c.add_init_script(CHEIA); c.add_init_script(OFF)
        pg = c.new_page(); pg.goto(B + '/'); pg.wait_for_timeout(1200)
        pg.fill('#fve', 'adm@teste.local'); pg.fill('#fvp', 'senha123'); pg.click('#fvf button[type=submit]')
        pronto(pg); return c, pg
    def pronto(pg):
        espera(pg, 'typeof S!="undefined"&&!!window.__SYNCOK&&S.lists.length>0&&!SYP&&(typeof GD=="undefined"||GD.mig||GD.ls)'); pg.wait_for_timeout(700)
    def espera(pg, js):   # a página proíbe eval, então confere por fora
        for _ in range(100):
            if pg.evaluate('()=>{try{return ' + js + '}catch(e){return false}}'): return
            pg.wait_for_timeout(250)
        raise RuntimeError('não ficou pronto: ' + js)
    def nuvem(pg, k): return pg.evaluate("async k=>JSON.parse((await FVC().from('team').select('*').eq('id',k).maybeSingle()).data.j)", k)
    def recarrega(pg): pg.reload(); pronto(pg)
    ed = "t=>{const s=S.songs[0];s.nota=t;save();return 's_'+s.id}"
    # A) cópia velha no aparelho não pode voltar por cima da nuvem
    c, pg = abre(False)
    pg.evaluate("()=>{Storage.prototype.setItem.call(sessionStorage,'__cheia','1')}")   # a memória enche a partir de agora
    k = pg.evaluate(ed, 'VALOR NOVO'); espera(pg, '!SYP')
    v1 = nuvem(pg, k).get('nota'); recarrega(pg); v2 = nuvem(pg, k).get('nota'); tela = pg.evaluate("k=>S.songs.find(s=>'s_'+s.id==k).nota", k)
    ok(v1 == v2 == tela == 'VALOR NOVO', 'guarda: memória cheia não devolve versão velha para a nuvem', str([v1, v2, tela])); c.close()
    # B) edição sem internet + app fechado: precisa subir ao reabrir (com a memória cheia e com ela normal; fechando na hora e depois)
    for cheia in (True, False):
        for ms in (60, 3000):
            c, pg = abre(cheia); pg.evaluate('()=>{__off()}'); k = pg.evaluate(ed, 'SEM REDE'); pg.wait_for_timeout(ms); recarrega(pg)
            v = nuvem(pg, k).get('nota'); ok(v == 'SEM REDE', f'guarda: edição sem internet sobrevive a fechar o app ({"memória cheia" if cheia else "memória normal"}, {"na hora" if ms < 1000 else "depois"})', str(v)); c.close()
    # C) outro aparelho muda, este recebe e fecha na hora: ao reabrir não pode desfazer
    c, pg = abre(True)
    k = pg.evaluate("""async()=>{const s=JSON.parse(JSON.stringify(S.songs[0]));s.nota='DO OUTRO APARELHO';const j=JSON.stringify(s),k='s_'+s.id;await FVC().from('team').upsert({id:k,j,u:Date.now()});syRecv({id:k,j});return k}""")
    recarrega(pg); v = nuvem(pg, k).get('nota'); ok(v == 'DO OUTRO APARELHO', 'guarda: alteração recebida de outro aparelho não é desfeita ao reabrir', str(v)); c.close()
    # D) os dois mudaram: vale a da nuvem e a daqui fica no histórico
    c, pg = abre(True); pg.evaluate('()=>{__off()}'); k = pg.evaluate(ed, 'DAQUI'); pg.wait_for_timeout(600)
    pg.evaluate("""async k=>{const j0=JSON.parse((await FVC().from('team').select('*').eq('id',k).maybeSingle()).data.j);j0.nota='DE LA';await FVC().from('team').upsert({id:k,j:JSON.stringify(j0),u:Date.now()})}""", k)
    recarrega(pg); n = nuvem(pg, k); ok(n.get('nota') == 'DE LA' and 'DAQUI' in json.dumps(n.get('hist') or []), 'guarda: conflito mantém a da nuvem e guarda a daqui no histórico', str([n.get('nota'), len(n.get('hist') or [])])); c.close()
    # E) atualização: aparelho com os arquivos da versão antiga (cópia sem marca + cópia velha na memória pequena)
    ANT = """async([modo])=>{const id=S.songs[0].id,k='s_'+id,o=JSON.parse(JSON.stringify(gdObj()));o.songs.find(x=>x.id==id).nota=modo=='velha'?'VELHA':'EDITADA SEM REDE';
     o.t=Date.now()+(modo=='velha'?-60000:60000);localStorage.removeItem('rep.pend');Storage.prototype.setItem.call(sessionStorage,'__cheia','');
     const n=JSON.parse(JSON.stringify(o));n.songs.find(x=>x.id==id).nota='MAIS VELHA AINDA';localStorage.setItem(KEY,JSON.stringify(n));clearTimeout(LSQ);LSQ=0;await idbP('snap',o);gdSalva=()=>{};return k}"""
    for modo, quer in (('velha', None), ('offline', 'EDITADA SEM REDE')):
        c, pg = abre(False); k = pg.evaluate(ANT, [modo]); recarrega(pg); v = nuvem(pg, k).get('nota')
        g_ = pg.evaluate("async()=>{const l=await idbG('legado'),s=await idbG('snap');return[!!(l&&l.key&&l.snap),s.v===2&&!!s.syh,localStorage.getItem(KEY)===null]}")
        ok(v == quer and all(g_), 'guarda: atualização ' + ('não ressuscita cópia velha' if modo == 'velha' else 'sobe a edição que estava só no aparelho') + ' e arquiva a cópia antiga', str([v, g_])); c.close()
    # F) aparelho sem IndexedDB: segue funcionando, inclusive com a memória cheia
    for cheia in (False, True):
        c, pg = abre(cheia, "Object.defineProperty(window,'indexedDB',{get(){throw new Error('sem idb')}});"); pg.evaluate('()=>{__off()}'); k = pg.evaluate(ed, 'SEM IDB'); pg.wait_for_timeout(900); recarrega(pg)
        v = nuvem(pg, k).get('nota'); ok(v == 'SEM IDB', f'guarda: sem o armazenamento grande a edição também sobrevive ({"cheia" if cheia else "normal"})', str(v)); c.close()
    # G) limpeza dos áudios antigos não apaga as cópias dos dados; diálogo já aberto não dá erro
    c, pg = abre(True)
    r = pg.evaluate("""async()=>{await idbP('http://x/y.mp3',{a:1});const b=S.band,ls=S.lists;S.band=true;offSt={fantasma:{urls:[]}};OFFT=0;try{await offAuto()}catch(e){}S.band=b;S.lists=ls;const o=[!!(await idbG('snap')),!(await idbG('http://x/y.mp3'))];
     const g=[S.songs[0],S.songs[1]];cfgD();try{mrgD(g.map(s=>s.id).join(','));o.push(/Juntar duplicadas/.test(dlg.textContent))}catch(e){o.push(String(e))}dlg.close();return o}""")
    ok(r == [True, True, True], 'guarda: limpar áudios antigos preserva os dados, e "Juntar duplicadas" abre sobre outro painel', str(r)); c.close()

if __name__ == '__main__':
    src = open(os.path.join(HERE, 'run.py'), encoding='utf-8').read(); i = src.index('class Q('); j = src.index('with sync_playwright() ' + 'as p:')
    F = []
    def ok(cond, nome, info=''):
        print(('✔ ' if cond else '✘ ') + nome + (f' — {info}' if info and not cond else '')); F.append(nome) if not cond else None
    g = {'ok': ok, '__name__': 'x', 'ROOT': os.path.abspath(HERE + '/../..'), 'HERE': HERE}
    exec("import json, os, re, sys, subprocess, threading, functools, http.server, tempfile\nfrom playwright.sync_api import sync_playwright\n" + src[i:j], g)
    with g['sync_playwright']() as p: rodar(p.chromium.launch(), g['B'], g['ctx_of'], g['STUB'], g['PUB'], ok)
    sys.exit(1 if F else 0)
