// Escala B6 - service worker do site da banda
// Página e dados: abre na hora com a última versão salva e atualiza por trás (a próxima abertura já vem nova).
// Áudios (media/): não passam por aqui; o app guarda os do culto no aparelho (IndexedDB).
const C='escalab6-v11',SHELL=['./','index.html','manifest.webmanifest','icon-180.png','icon-192.png','icon-512.png'];
self.addEventListener('install',e=>{e.waitUntil(caches.open(C).then(c=>c.addAll(SHELL)).catch(()=>{}));self.skipWaiting()});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==C).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener('fetch',e=>{const r=e.request;if(r.method!=='GET')return;const u=new URL(r.url);
 if(u.host==='cdn.jsdelivr.net'){e.respondWith(caches.open(C).then(c=>c.match(r).then(m=>m||fetch(r).then(x=>{if(x&&(x.ok||x.type==='opaque'))c.put(r,x.clone());return x}))));return}
 if(u.origin!==location.origin||u.pathname.includes('/media/')||r.headers.has('range'))return;
 /* app.js?v=N só vale junto com o index.html que pede o mesmo N: guarda por N e só aceita da rede a cópia cujo VER bate com N
    (evita a página antiga rodar com o código novo depois de uma publicação, o que desconfigurava a tela) */
 if(u.origin===location.origin&&/\/app\.js$/.test(u.pathname)&&/^\d+$/.test(u.searchParams.get('v')||'')){const v=u.searchParams.get('v'),k=u.origin+u.pathname+'?v='+v;
  e.respondWith(caches.open(C).then(async c=>{const m=await c.match(k);if(m)return m;
   try{const x=await fetch(r);if(x&&x.status===200&&x.type==='basic'){const y=x.clone(),z=x.clone();y.text().then(async t=>{const mm=/const VER='[^']*· (\d+)'/.exec(t);if(mm&&mm[1]===v){await c.put(k,z);for(const q of await c.keys())if(/\/app\.js\?v=/.test(q.url)&&q.url!==k)c.delete(q)}}).catch(()=>{})}return x}
   catch(err){const o=await caches.match(u.origin+u.pathname,{ignoreSearch:true});return o||Response.error()}}));return}
 const key=u.origin+u.pathname,net=()=>fetch(r).then(x=>{if(x&&x.status===200&&x.type==='basic'){const c=x.clone();caches.open(C).then(k=>k.put(key,c)).catch(()=>{})}return x}),
  old=()=>caches.match(key,{ignoreSearch:true}).then(m=>m||(r.mode==='navigate'?caches.match('index.html',{ignoreSearch:true}).then(x=>x||caches.match('./')):undefined));
 /* versao.json e pedidos de "buscar de novo": sempre pela rede (com a cópia salva se estiver sem internet) */
 if(/versao\.json$/.test(u.pathname)||r.cache==='reload'||r.cache==='no-store'){e.respondWith(net().catch(()=>old().then(m=>m||Response.error())));return}
 /* o resto: abre na hora com a última versão salva e atualiza a cópia por trás */
 e.respondWith(caches.match(key,{ignoreSearch:true}).then(m=>{const n=net();if(m){e.waitUntil(n.then(()=>{},()=>{}));return m}return n.catch(()=>old().then(x=>x||Response.error()))}))});
// avisos no celular (notificações de repertório publicado)
self.addEventListener('push',e=>{let d={};try{d=e.data?e.data.json():{}}catch(x){d={title:'Escala B6',body:e.data?e.data.text():''}}
 e.waitUntil(self.registration.showNotification(d.title||'Escala B6',{body:d.body||'',icon:'icon-192.png',badge:'icon-192.png',tag:d.tag||'escala-b6',renotify:true,data:{url:d.url||self.registration.scope}}))});
self.addEventListener('notificationclick',e=>{e.notification.close();const u=(e.notification.data&&e.notification.data.url)||self.registration.scope;
 e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(cs=>{for(const c of cs){if(c.url.startsWith(self.registration.scope)&&'focus' in c){return c.focus()}}return clients.openWindow(u)}))});
