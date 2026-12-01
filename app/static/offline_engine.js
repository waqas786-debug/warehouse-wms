(function() {
  const QUEUE_KEY = "mologix_offline_queue_v1";

  function getQueue() {
    try { return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]"); }
    catch (_) { return []; }
  }

  function saveQueue(q) {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(q));
    updateOfflineBadge();
  }

  function updateOfflineBadge() {
    let badge = document.getElementById("mologix-net-badge");
    if (!badge) {
      badge = document.createElement("div");
      badge.id = "mologix-net-badge";
      badge.style.cssText = "display:block;width:100%;text-align:center;margin:6px 0 8px 0;padding:5px 10px;border-radius:8px;font-size:11.5px;font-weight:700;";
      const sidebar = document.querySelector("nav.sidebar");
      const logoutEl = sidebar ? (sidebar.querySelector('a[href*="logout"]') || sidebar.lastElementChild) : null;
      if (sidebar && logoutEl) {
        sidebar.insertBefore(badge, logoutEl);
      } else if (sidebar) {
        sidebar.appendChild(badge);
      } else {
        badge.style.cssText = "position:fixed;top:14px;right:260px;z-index:9998;padding:4px 12px;border-radius:20px;font-size:11px;font-weight:700;";
        document.body.appendChild(badge);
      }
    }
    const pending = getQueue().length;
    if (!navigator.onLine) {
      badge.style.background = "#fee2e2";
      badge.style.color = "#b91c1c";
      badge.style.border = "1px solid #fca5a5";
      badge.innerText = "● Offline Mode" + (pending ? ` (${pending})` : "");
    } else if (pending > 0) {
      badge.style.background = "#fef3c7";
      badge.style.color = "#b45309";
      badge.style.border = "1px solid #fcd34d";
      badge.innerText = `● Syncing (${pending})...`;
    } else {
      badge.style.background = "#dcfce7";
      badge.style.color = "#15803d";
      badge.style.border = "1px solid #86efac";
      badge.innerText = "● Online • Live Synced";
    }
  }

  // Intercept /pos/checkout and /khata/add when offline and queue them locally
  const origFetch = window.fetch;
  window.fetch = async function(url, opts) {
    const isOfflinePost = !navigator.onLine && opts && opts.method === "POST" &&
      (String(url).includes("/pos/checkout") || String(url).includes("/khata/add"));

    if (isOfflinePost) {
      const q = getQueue();
      q.push({ url: String(url), body: opts.body, time: new Date().toISOString() });
      saveQueue(q);
      const parsed = JSON.parse(opts.body || "{}");
      if (String(url).includes("/pos/checkout")) {
        return new Response(JSON.stringify({
          ok: true,
          invoice_no: "OFFLINE-" + Date.now().toString().slice(-6),
          date: new Date().toLocaleString(),
          customer: parsed.customer_name || "Walk-in (Offline)",
          payment_method: parsed.payment_method || "Cash",
          subtotal: (parsed.items || []).reduce((a, b) => a + b.qty * b.price, 0),
          discount: parsed.discount || 0,
          grand_total: Math.max(0, (parsed.items || []).reduce((a, b) => a + b.qty * b.price, 0) - (parsed.discount || 0)),
          items: (parsed.items || []).map(it => ({ name: it.name, qty: it.qty, rate: it.price, total: it.qty * it.price }))
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({ ok: true, offline: true }), {
        status: 200, headers: { "Content-Type": "application/json" }
      });
    }
    return origFetch.apply(this, arguments);
  };

  async function flushOfflineQueue() {
    if (!navigator.onLine) return;
    const q = getQueue();
    if (!q.length) { updateOfflineBadge(); return; }
    const remaining = [];
    for (const item of q) {
      try {
        const res = await origFetch(item.url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: item.body
        });
        if (!res.ok) remaining.push(item);
      } catch (_) {
        remaining.push(item);
      }
    }
    saveQueue(remaining);
  }

  window.addEventListener("online", flushOfflineQueue);
  window.addEventListener("offline", updateOfflineBadge);
  window.addEventListener("load", () => {
    updateOfflineBadge();
    flushOfflineQueue();
  });
})();
