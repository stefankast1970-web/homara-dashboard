const HOMARA_WIDGET_TAG = "homara-project-leitstand";

// A scoped fetch handler makes HOMARA recognizable as an installable PWA.
// Requests still go directly to Flask/Tailscale; offline caching is deliberately omitted.
self.addEventListener("fetch", () => {});

async function updateHomaraWidget(widget) {
  if (!widget || !self.widgets) return;
  const [templateResponse, dataResponse] = await Promise.all([
    fetch(widget.definition.msAcTemplate, { cache: "no-store", credentials: "include" }),
    fetch(widget.definition.data, { cache: "no-store", credentials: "include" }),
  ]);
  if (!templateResponse.ok || !dataResponse.ok) return;
  const [template, data] = await Promise.all([templateResponse.text(), dataResponse.text()]);
  await self.widgets.updateByTag(widget.definition.tag, { template, data });
}

async function refreshHomaraWidget() {
  if (!self.widgets) return;
  const widget = await self.widgets.getByTag(HOMARA_WIDGET_TAG);
  if (widget) await updateHomaraWidget(widget);
}

self.addEventListener("widgetinstall", (event) => {
  event.waitUntil((async () => {
    if (self.registration.periodicSync && event.widget.definition.update) {
      const tags = await self.registration.periodicSync.getTags();
      if (!tags.includes(HOMARA_WIDGET_TAG)) {
        await self.registration.periodicSync.register(HOMARA_WIDGET_TAG, {
          minInterval: event.widget.definition.update * 1000,
        });
      }
    }
    await updateHomaraWidget(event.widget);
  })());
});

self.addEventListener("widgetresume", (event) => {
  event.waitUntil(updateHomaraWidget(event.widget));
});

self.addEventListener("widgetuninstall", (event) => {
  if (!self.registration.periodicSync || event.widget.instances.length !== 1) return;
  event.waitUntil(self.registration.periodicSync.unregister(HOMARA_WIDGET_TAG));
});

self.addEventListener("periodicsync", (event) => {
  if (event.tag === HOMARA_WIDGET_TAG) event.waitUntil(refreshHomaraWidget());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(Promise.all([self.clients.claim(), refreshHomaraWidget()]));
});

self.addEventListener("widgetclick", (event) => {
  if (event.action === "open-projects") {
    event.waitUntil(self.clients.openWindow("/projects"));
  } else if (event.action === "refresh-projects") {
    event.waitUntil(refreshHomaraWidget());
  }
});
