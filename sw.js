const CACHE='tasks-pwa-v21';
const ASSETS=['./','./index.html','./manifest.webmanifest','./icon-192.png','./icon-512.png',
  './bg-night.jpg',
  './bg-bike-1.jpg','./bg-bike-2.jpg','./bg-bike-3.jpg',
  './bg-mt-1.jpg','./bg-mt-2.jpg','./bg-mt-3.jpg','./bg-mt-4.jpg','./bg-mt-5.jpg','./bg-mt-6.jpg'];

self.addEventListener('install',e=>{
  e.waitUntil(caches.open(CACHE).then(c=>c.addAll(ASSETS)).then(()=>self.skipWaiting()));
});
self.addEventListener('activate',e=>{
  e.waitUntil(caches.keys().then(keys=>
    Promise.all(keys.filter(k=>k!==CACHE).map(k=>caches.delete(k)))
  ).then(()=>self.clients.claim()));
});
self.addEventListener('fetch',e=>{
  if(e.request.method!=='GET')return;
  e.respondWith(
    caches.match(e.request).then(hit=>hit||fetch(e.request).then(resp=>{
      const copy=resp.clone();
      caches.open(CACHE).then(c=>c.put(e.request,copy));
      return resp;
    }).catch(()=>caches.match('./index.html')))
  );
});
