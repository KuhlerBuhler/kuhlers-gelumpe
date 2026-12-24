/** The drawing tools of the start image editor as pixel numbers (y * width + x); the page sets or clears them. */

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
