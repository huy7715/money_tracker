const CACHE_NAME = 'money-tracker-pwa-v8';
const PRECACHE_URLS = __PRECACHE_URLS__;

function fetchWithTimeout(request, timeoutMs = 2000) {
    return new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error('timeout')), timeoutMs);
        fetch(request).then(
            (resp) => {
                clearTimeout(timer);
                resolve(resp);
            },
            (err) => {
                clearTimeout(timer);
                reject(err);
            }
        );
    });
}

self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME)
            .then((cache) =>
                Promise.all(
                    PRECACHE_URLS.map((url) =>
                        cache.add(url).catch((err) => console.warn('Precache skip:', url, err))
                    )
                )
            )
            .then(() => self.skipWaiting())
    );
});

self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(keys.filter((k) => k.startsWith('money-tracker-pwa-') && k !== CACHE_NAME).map((k) => caches.delete(k)))
        ).then(() => self.clients.claim())
    );
});

self.addEventListener('fetch', (event) => {
    const req = event.request;
    if (req.method !== 'GET') return;

    const url = new URL(req.url);

    // Never cache live API / Socket.IO / health endpoints
    if (
        url.origin === self.location.origin &&
        (url.pathname.startsWith('/api/') ||
            url.pathname.startsWith('/socket.io/') ||
            url.pathname === '/health' ||
            url.pathname === '/export')
    ) {
        return;
    }

    // Cache same-origin static assets & CDN UI libraries (cache-first with background refresh)
    const isSameOriginStatic = url.origin === self.location.origin && url.pathname.startsWith('/static/');
    const isCdnAsset =
        url.hostname.includes('cdn.jsdelivr.net') ||
        url.hostname.includes('cdnjs.cloudflare.com') ||
        url.hostname.includes('fonts.googleapis.com') ||
        url.hostname.includes('fonts.gstatic.com');

    if (isSameOriginStatic || isCdnAsset) {
        event.respondWith(
            caches.open(CACHE_NAME).then((cache) =>
                cache.match(req).then((cached) => {
                    const networkFetch = fetchWithTimeout(req, 3000).then((resp) => {
                        if (resp && (resp.status === 200 || resp.type === 'opaque')) {
                            cache.put(req, resp.clone());
                        }
                        return resp;
                    }).catch(() => cached || cache.match(req, { ignoreSearch: true }));
                    return cached || networkFetch;
                })
            )
        );
        return;
    }

    // Only the dashboard can populate or use the offline shell.
    if (req.mode === 'navigate' && url.origin === self.location.origin && url.pathname === '/') {
        event.respondWith(
            fetchWithTimeout(req, 2000)
                .then((resp) => {
                    if (resp && !resp.redirected && resp.status === 200) {
                        const copy = resp.clone();
                        caches.open(CACHE_NAME).then((cache) => cache.put('/', copy));
                    }
                    return resp;
                })
                .catch(() =>
                    caches.open(CACHE_NAME).then((cache) =>
                        cache.match(req, { ignoreSearch: true })
                            .then((c) => c || cache.match('/'))
                    ).then((fallback) =>
                        fallback || new Response(
                            '<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><body style="font-family:sans-serif;text-align:center;padding:3rem;background:#f8fafc;color:#1f2937"><h2>Chưa có bản lưu offline</h2><p>Hãy mở Money Tracker khi có mạng để dùng ngoại tuyến.</p><button onclick="location.reload()" style="padding:12px 24px;border:none;border-radius:10px;background:#6366f1;color:#fff;font-size:16px;font-weight:600">Thử lại</button></body></html>',
                            { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } }
                        )
                    )
                )
        );
    }
});
