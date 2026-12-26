/**
 * The drawing tools of the start image editor as pixel numbers (y * width + x); the page sets or clears them.
 * Below them the layers a picture is put together from.
 */

const stamp = (out, [x, y], size, { width, height }) => {
  const from = Math.floor((size - 1) / 2);
  for (let dy = 0; dy < size; dy++) {
    for (let dx = 0; dx < size; dx++) {
      const px = x - from + dx, py = y - from + dy;
      if (px >= 0 && py >= 0 && px < width && py < height) out.add(py * width + px);
    }
  }
};

const walk = (out, a, b, size, area) => {
  const steps = Math.max(Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]), 1);
  for (let i = 0; i <= steps; i++) stamp(out, [Math.round(a[0] + (b[0] - a[0]) * i / steps), Math.round(a[1] + (b[1] - a[1]) * i / steps)], size, area);
};

/** A line from `a` to `b` without gaps, `size` pixels thick. */
export function linePixels(a, b, size, area) {
  const out = new Set();
  walk(out, a, b, size, area);
  return out;
}

/** The outline of the rectangle with the corners `a` and `b`. */
export function rectPixels(a, b, size, area) {
  const out = new Set();
  const corners = [a, [b[0], a[1]], b, [a[0], b[1]]];
  corners.forEach((c, i) => walk(out, c, corners[(i + 1) % 4], size, area));
  return out;
}

/** The area of one value around `at`, up to its edges; diagonal neighbours do not connect. */
export function fillPixels(pixels, [x, y], { width, height }) {
  const out = new Set();
  if (x < 0 || y < 0 || x >= width || y >= height) return out;
  const start = y * width + x;
  const open = [start];
  out.add(start);
  while (open.length) {
    const i = open.pop();
    const col = i % width;
    for (const [next, inside] of [[i - 1, col > 0], [i + 1, col < width - 1], [i - width, i >= width], [i + width, i < width * (height - 1)]]) {
      if (inside && !out.has(next) && pixels[next] === pixels[start]) { out.add(next); open.push(next); }
    }
  }
  return out;
}

/** `pixels` of `from.width` x `from.height` at another size, nearest pixel. */
export function scalePixels(pixels, from, to) {
  const out = new Uint8Array(to.width * to.height);
  for (let y = 0; y < to.height; y++) {
    const row = Math.floor((y + 0.5) * from.height / to.height) * from.width;
    for (let x = 0; x < to.width; x++) out[y * to.width + x] = pixels[row + Math.floor((x + 0.5) * from.width / to.width)];
  }
  return out;
}

/** The pixels of a rectangle that lies inside the picture. */
export function cutPixels(pixels, { x, y, width, height }, area) {
  const out = new Uint8Array(width * height);
  for (let row = 0; row < height; row++) out.set(pixels.subarray((y + row) * area.width + x, (y + row) * area.width + x + width), row * width);
  return out;
}

/**
 * The layers from the bottom up as one picture. A layer is either `{ drawn }`, 0 or 1 per pixel and -1 where the one below
 * shows, or a piece `{ x, y, width, height, pixels, invert, see }` that may reach over the edges; with `see` its light pixels
 * show what is below. Around the letters of a piece with `text` what is below always shows, whatever colour they have.
 */
export function flatten(layers, area) {
  const out = new Uint8Array(area.width * area.height);
  for (const layer of layers) {
    if (layer.drawn) {
      layer.drawn.forEach((v, i) => { if (v >= 0) out[i] = v; });
      continue;
    }
    const { x, y, width, height, pixels, invert, see, text } = layer;
    for (let py = Math.max(0, y); py < Math.min(area.height, y + height); py++) {
      for (let px = Math.max(0, x); px < Math.min(area.width, x + width); px++) {
        const set = pixels[(py - y) * width + px - x];
        const v = set ^ (invert ? 1 : 0);
        if (text ? set : v || !see) out[py * area.width + px] = v;
      }
    }
  }
  return out;
}
