// A read-only adapter for the Studio player's virtual URLs. Never intercept API routes.
const blobs = new Map();
self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", event => {
  const request = event.request, url = new URL(request.url);
  const path = /^\/assets\/recording-stream\/(operator|preview)\/([a-f0-9]{32})\/(camera-[a-zA-Z0-9_-]+\.browser\.mp4)$/.exec(url.pathname);
  if (request.method !== "GET" || url.origin !== self.location.origin || !path || url.search || !event.clientId) return;
  event.respondWith(serve(request, path, event.clientId));
});
async function serve(request, [, mode, run, file], client) {
  const key = client + "/" + run + "/" + file;
  const now = Date.now();
  for (const [k, item] of blobs) if (now - item.used > 60000) blobs.delete(k);
  let item = blobs.get(key);
  if (!item) {
    const source = mode === "operator"
      ? "/api/hardware/experiment/video?" + new URLSearchParams({session:run, file})
      : "/api/live/evidence/" + run + "/video/" + file;
    const data = fetch(source, {cache:"no-store",redirect:"error"}).then(async r => {
      if (!r.ok || r.headers.get("Content-Type")?.split(";")[0] !== "video/mp4") throw Error("Preview unavailable");
      return r.blob();
    });
    item = {data,used:now};
    if (blobs.size >= 2) blobs.delete(blobs.keys().next().value);
    blobs.set(key,item);
  }
  item.used=now;
  let blob;
  try {blob = await item.data;} catch {blobs.delete(key); return new Response(null,{status:503});}
  const size=blob.size, range=request.headers.get("Range");
  const headers={"Content-Type":"video/mp4","Accept-Ranges":"bytes","Cache-Control":"no-store"};
  if (!range) return new Response(blob,{headers:{...headers,"Content-Length":String(size)}});
  const m=/^bytes=(\d*)-(\d*)$/.exec(range);
  const first=m && (m[1] ? Number(m[1]) : Math.max(0,size-Number(m[2])));
  const last=m && (m[1] && m[2] ? Math.min(size-1,Number(m[2])) : size-1);
  if (!m || !(m[1] || m[2]) || !Number.isSafeInteger(first) || !Number.isSafeInteger(last) || first>last || first>=size)
    return new Response(null,{status:416,headers:{...headers,"Content-Range":"bytes */"+size}});
  return new Response(blob.slice(first,last+1),{status:206,headers:{...headers,
    "Content-Length":String(last-first+1),"Content-Range":`bytes ${first}-${last}/${size}`}});
}
