'use strict';
const CACHE='bank-public-shell-assistant-v66';
const SHELL=['/reply-reveal.js','/','/style.css','/assistant.css','/refined.css','/answers.js','/transfer.js','/transfer-image.js','/business-records.js','/wealth-guide.js','/wealth-catalog.js','/assistant-services.js','/related-questions.js','/app.js','/p1.js','/p2.js','/voice.js','/voice-input.js','/icon.svg','/manifest.webmanifest'];
SHELL.push('/wealth-chat.js');
SHELL.push('/bills-chat.js','/bill-charts.js','/savings-actions.js','/spending-insights.js','/subscription-chat.js','/redemption-chat.js');
SHELL.push('/insights-privacy.js');
SHELL.push('/workflow-navigation.js');
SHELL.push('/user-profile.js');
SHELL.push('/fund-calendar.js');
SHELL.push('/service-followup.js');
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(SHELL)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>key.startsWith('bank-public-shell-')&&key!==CACHE).map(key=>caches.delete(key)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{
  const url=new URL(event.request.url);
  // Never intercept APIs, authorization, writes or cross-origin traffic.
  if(event.request.method!=='GET'||url.origin!==self.location.origin||!SHELL.includes(url.pathname)||url.search)return;
  event.respondWith(fetch(event.request).then(response=>{if(response.ok){const clone=response.clone();event.waitUntil(caches.open(CACHE).then(cache=>cache.put(event.request,clone)));}return response;}).catch(()=>caches.match(event.request)));
});
