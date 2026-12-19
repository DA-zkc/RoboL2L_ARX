// Poll each visible camera independently, with one request per tile in flight.
export function cameraGrid(names) {
  const feeds = new Map();

  function clear(img, message) {
    if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src);
    img.removeAttribute("src");
    img.hidden = true;
    img.nextElementSibling.hidden = false;
    img.nextElementSibling.textContent = message;
  }

  function stop(img) {
    const feed = feeds.get(img);
    feeds.delete(img);
    clearTimeout(feed.timer);
    feed.controller.abort();
    clear(img, "Waiting for a physical frame");
  }

  async function poll(img, feed) {
    let url;
    try {
      const response = await fetch(feed.path, {
        cache: "no-store",
        signal: AbortSignal.any([
          feed.controller.signal,
          AbortSignal.timeout(4500),
        ]),
      });
      if (!response.ok) throw Error("Frame unavailable");
      url = URL.createObjectURL(await response.blob());
      const decoded = new Image();
      decoded.src = url;
      await decoded.decode();
      if (feeds.get(img) !== feed || !img.isConnected || document.hidden)
        return;
      if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src);
      img.src = url;
      url = null;
      img.hidden = false;
      img.nextElementSibling.hidden = true;
    } catch {
      if (feeds.get(img) === feed)
        clear(img, "Frame unavailable. Check this feed in Hardware.");
    } finally {
      if (url) URL.revokeObjectURL(url);
      if (feeds.get(img) === feed && img.isConnected && !document.hidden)
        feed.timer = setTimeout(() => poll(img, feed), 1250);
    }
  }

  return {
    markup: () =>
      Object.entries(names)
        .map(
          ([role, label]) =>
            `<figure><figcaption>${label}</figcaption><div class="grid-frame"><img data-mosaic="${role}" alt="${label} camera" hidden><small>Waiting for a physical frame</small></div></figure>`,
        )
        .join(""),
    sync(physical, kind) {
      const images = document.hidden
        ? []
        : [
            ...document.querySelectorAll(
              "#cal-cameras [data-mosaic], #details[open] [data-mosaic]",
            ),
          ];
      for (const img of feeds.keys()) if (!images.includes(img)) stop(img);
      for (const img of images) {
        const role = img.dataset.mosaic,
          cam = physical?.cameras?.[role];
        const key = JSON.stringify([physical?.session, cam?.serial, kind]);
        const ready = physical?.online && cam?.available;
        const current = feeds.get(img);
        if (ready && current?.key === key) continue;
        if (current) stop(img);
        if (!ready) {
          clear(
            img,
            physical === null
              ? "Waiting for a physical frame"
              : "Camera unavailable. Check its connection in Hardware.",
          );
          continue;
        }
        const feed = {
          key,
          path: `/api/live/frame/${role}/${kind}`,
          controller: new AbortController(),
        };
        feeds.set(img, feed);
        poll(img, feed);
      }
    },
  };
}
