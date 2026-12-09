/* Policy and channel-mode codec. The byte layout matches firmware-source/policy. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.Uv5Policy = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const RECORD_LEN = 176;
  const BODY_LEN = 168;
  const WRITE_LEN = 178;
  const MAX_RANGES = 8;
  const PIN_NONE = 0xffff;
  const WIRE_ADDR = 0xb100;
  const BOARD_ID = "5RHNRFB-YP07";
  const MAGIC = [0x55, 0x35, 0x50, 0x4c]; // U5PL

  function crc16(data) {
    let crc = 0;
    const bytes = data instanceof Uint8Array ? data : Uint8Array.from(data);
    for (let i = 0; i < bytes.length; i++) {
      crc ^= bytes[i] << 8;
      for (let b = 0; b < 8; b++) crc = crc & 0x8000 ? ((crc << 1) ^ 0x1021) & 0xffff : (crc << 1) & 0xffff;
    }
    return crc;
  }

  function u16(b, at) { return b[at] | (b[at + 1] << 8); }
  function u32(b, at) { return (b[at] | (b[at + 1] << 8) | (b[at + 2] << 16) | (b[at + 3] << 24)) >>> 0; }
  function put16(b, at, v) { b[at] = v & 255; b[at + 1] = (v >> 8) & 255; }
  function put32(b, at, v) {
    b[at] = v & 255; b[at + 1] = (v >> 8) & 255; b[at + 2] = (v >> 16) & 255; b[at + 3] = (v >>> 24) & 255;
  }

  function airMode(v) { return v === 1 || v === 2 ? v : 0; }
  function channelMode(record) { return airMode(record[19]); }
  function setChannelMode(record, mode) { record[19] = airMode(mode); }

  function encode(policy) {
    const b = new Uint8Array(RECORD_LEN);
    b.set(MAGIC);
    b[4] = 1;
    b[5] = policy.enforced ? 1 : 0;
    put16(b, 6, policy.pin == null ? PIN_NONE : policy.pin);
    b[8] = Math.min(policy.theme || 0, 4);
    b[9] = Math.min(policy.font || 0, 2);
    b[10] = Math.min(policy.keyBeep || 0, 4);
    b[11] = Math.min(policy.bootChirp || 0, 3);
    b[12] = Math.min(policy.splashMode || 0, 3);
    b[37] = Math.min(policy.roger || 0, 6);
    const ranges = (policy.ranges || []).slice(0, MAX_RANGES);
    b[13] = ranges.length;
    put16(b, 14, policy.fg == null ? 0xffff : policy.fg);
    put16(b, 16, policy.bg || 0);
    put16(b, 18, policy.accent || 0);
    const text = policy.splashText || "";
    for (let i = 0; i < 16; i++) b[20 + i] = i < text.length ? text.charCodeAt(i) : 0xff;
    ranges.forEach((r, i) => {
      const at = 40 + i * 16;
      put32(b, at, r.lowHz >>> 0);
      put32(b, at + 4, r.highHz >>> 0);
      b[at + 8] = airMode(r.mode);
      const name = (r.name || "").slice(0, 7);
      for (let c = 0; c < 7; c++) b[at + 9 + c] = c < name.length ? name.charCodeAt(c) : 0;
    });
    put16(b, BODY_LEN, crc16(b.subarray(0, BODY_LEN)));
    return b;
  }

  function decode(bytes) {
    const b = bytes instanceof Uint8Array ? bytes : Uint8Array.from(bytes);
    if (b.length < RECORD_LEN || b[0] !== MAGIC[0] || b[1] !== MAGIC[1] || b[2] !== MAGIC[2] || b[3] !== MAGIC[3] || b[4] !== 1) return null;
    if (crc16(b.subarray(0, BODY_LEN)) !== u16(b, BODY_LEN)) return null;
    const ranges = [];
    const n = Math.min(b[13], MAX_RANGES);
    for (let i = 0; i < n; i++) {
      const at = 40 + i * 16;
      let name = "";
      for (let c = 0; c < 7; c++) {
        const ch = b[at + 9 + c];
        if (ch === 0 || ch === 0xff) break;
        name += String.fromCharCode(ch);
      }
      ranges.push({ lowHz: u32(b, at), highHz: u32(b, at + 4), mode: airMode(b[at + 8]), name });
    }
    let splash = "";
    for (let i = 0; i < 16; i++) {
      const ch = b[20 + i];
      if (ch === 0 || ch === 0xff) break;
      splash += String.fromCharCode(ch);
    }
    return {
      enforced: b[5] !== 0,
      pin: u16(b, 6),
      pinRequired: b[36] !== 0,
      theme: Math.min(b[8], 4),
      font: Math.min(b[9], 2),
      keyBeep: Math.min(b[10], 4),
      bootChirp: Math.min(b[11], 3),
      splashMode: Math.min(b[12], 3),
      fg: u16(b, 14),
      bg: u16(b, 16),
      accent: u16(b, 18),
      splashText: splash,
      roger: Math.min(b[37], 6),
      ranges,
    };
  }

  function covers(policy, hz, tx) {
    return policy.ranges.some(r => r.lowHz < r.highHz && hz >= r.lowHz && hz <= r.highHz && (tx ? r.mode !== 1 : r.mode !== 2));
  }

  function mayTransmit(policy, txHz, channel, legacyOk) {
    if (airMode(channel) === 1 || !txHz) return false;
    if (policy && policy.enforced) return covers(policy, txHz, true);
    return !!legacyOk;
  }

  function mayReceive(policy, rxHz, channel) {
    if (airMode(channel) === 2 || !rxHz) return false;
    if (policy && policy.enforced) return covers(policy, rxHz, false);
    return true;
  }

  function writeAuthorized(storedPin, presented) {
    return storedPin == null || storedPin === PIN_NONE || storedPin === presented;
  }

  return {
    RECORD_LEN, WRITE_LEN, MAX_RANGES, PIN_NONE, WIRE_ADDR, BOARD_ID,
    crc16, encode, decode, channelMode, setChannelMode, mayTransmit, mayReceive, writeAuthorized, airMode,
  };
});
