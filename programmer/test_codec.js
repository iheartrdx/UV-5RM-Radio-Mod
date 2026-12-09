const fs = require("fs");
const path = require("path");
const codec = require("./codec.js");
const assert = require("assert");

const SAMPLE = fs.readFileSync(path.join(__dirname, "golden.hex"), "ascii").trim();

const policy = {
  enforced: true, pin: 1234, theme: 4, font: 1, keyBeep: 2, bootChirp: 1, splashMode: 3,
  fg: 0xffff, bg: 0, accent: 0x07e0, splashText: "TEST",
  ranges: [
    { lowHz: 144000000, highHz: 148000000, mode: 0, name: "VHF2M" },
    { lowHz: 430000000, highHz: 439999999, mode: 1, name: "BELOW40" },
  ],
};

const raw = codec.encode(policy);
assert.strictEqual(Buffer.from(raw).toString("hex"), SAMPLE);
const back = codec.decode(raw);
assert.strictEqual(back.ranges[1].mode, 1);
assert.strictEqual(back.splashText, "TEST");
assert.strictEqual(codec.mayTransmit(back, 435000000, 0, true), false);
assert.strictEqual(codec.mayReceive(back, 435000000, 0), true);
assert.strictEqual(codec.mayTransmit(back, 146520000, 1, true), false);
assert.strictEqual(codec.mayReceive(back, 146520000, 2), false);
assert.strictEqual(codec.mayTransmit(null, 146520000, 0, false), false);
const rec = new Uint8Array(32);
rec[17] = 0x05;
codec.setChannelMode(rec, 2);
assert.strictEqual(rec[17], 0x05);
assert.strictEqual(codec.channelMode(rec), 2);
const styled = Object.assign({}, policy, { theme: 2, roger: 4, splashText: "CALL" });
const styledRaw = codec.encode(styled);
assert.strictEqual(styledRaw[8], 2);
assert.strictEqual(styledRaw[37], 4);
assert.strictEqual(String.fromCharCode(...styledRaw.subarray(20, 24)), "CALL");
assert.strictEqual(codec.decode(styledRaw).roger, 4);
console.log("codec.js ok");
