const rotate = (v: number, n: number) => v << n | v >>> 32 - n;

function sha1(bytes: Uint8Array): Uint8Array {
  const size = (bytes.length + 9 + 63 >> 6) * 64, padded = new Uint8Array(size), view = new DataView(padded.buffer);
  padded.set(bytes);
  padded[bytes.length] = 0x80;
  view.setUint32(size - 4, bytes.length * 8);
  const h = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476, 0xc3d2e1f0], w = new Int32Array(80);
  for (let at = 0; at < size; at += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getInt32(at + i * 4);
    for (let i = 16; i < 80; i++) w[i] = rotate(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
    let [a, b, c, d, e] = h;
    for (let i = 0; i < 80; i++) {
      const [f, k] = i < 20 ? [b & c | ~b & d, 0x5a827999] : i < 40 ? [b ^ c ^ d, 0x6ed9eba1] : i < 60 ? [b & c | b & d | c & d, 0x8f1bbcdc] : [b ^ c ^ d, 0xca62c1d6];
      [a, b, c, d, e] = [rotate(a, 5) + f + e + k + w[i] | 0, a, rotate(b, 30), c, d];
    }
    [a, b, c, d, e].forEach((v, i) => { h[i] = h[i] + v | 0; });
  }
  const out = new Uint8Array(20), result = new DataView(out.buffer);
  h.forEach((v, i) => result.setInt32(i * 4, v));
  return out;
}

const NAMESPACE = '950ee756-2940-59be-8e4b-a070d653c167'.replace(/-/g, '').match(/../g)!.map((v) => parseInt(v, 16));

/** The id figma_tree.py gives an object with this key: `equipment:<data-code>` for equipment. */
export function figmaId(key: string): string {
  const text = new TextEncoder().encode(key), bytes = new Uint8Array(16 + text.length);
  bytes.set(NAMESPACE);
  bytes.set(text, 16);
  const id = sha1(bytes);
  id[6] = id[6] & 0x0f | 0x50;
  id[8] = id[8] & 0x3f | 0x80;
  const hex = [...id.subarray(0, 16)].map((v) => v.toString(16).padStart(2, '0')).join('');
  return `_${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
