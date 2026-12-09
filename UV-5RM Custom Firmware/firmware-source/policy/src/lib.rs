#![cfg_attr(not(test), no_std)]
//! User frequency ranges, per-channel RX/TX mode, and the styling block the
//! programmer writes into external flash.
//!
//! This crate is `no_std` so the firmware can link it, and it is the piece
//! the host tests exercise. It does not know about the radio's legacy
//! band-lock presets: when a record is not enforced, the caller passes that
//! decision in as `legacy_ok`.

use core::cmp::Ord;
use core::iter::Iterator;

/// External NOR address of the policy sector. One 4 KB sector, not used by
/// channels, the quick-message table, or the message log.
pub const NOR_ADDR: u32 = 0x001E_0000;
/// Programming-port address. It is not a NOR address; the firmware maps it.
pub const WIRE_ADDR: u16 = 0xB100;

pub const RECORD_LEN: usize = 176;
pub const BODY_LEN: usize = 168;
/// Cable write is the current PIN, then the record.
pub const WRITE_LEN: usize = 2 + RECORD_LEN;

pub const MAGIC: [u8; 4] = *b"U5PL";
pub const VERSION: u8 = 1;
pub const MAX_RANGES: usize = 8;
pub const PIN_NONE: u16 = 0xFFFF;

/// Boot-screen text the stock radio shows for the board this tree builds.
pub const BOARD_ID: &str = "5RHNRFB-YP07";

pub fn board_id_ok(text: &str) -> bool {
    text == BOARD_ID
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
#[repr(u8)]
pub enum AirMode {
    Both = 0,
    RxOnly = 1,
    TxOnly = 2,
}

impl AirMode {
    pub fn from_u8(v: u8) -> Self {
        match v {
            1 => Self::RxOnly,
            2 => Self::TxOnly,
            _ => Self::Both,
        }
    }

    pub fn allows_rx(self) -> bool {
        self != Self::TxOnly
    }

    pub fn allows_tx(self) -> bool {
        self != Self::RxOnly
    }
}

/// Byte 19 of a 32-byte channel record. Bytes 16-18 (scramble and band mask)
/// are left alone.
pub fn channel_air_mode(record: &[u8]) -> AirMode {
    AirMode::from_u8(record.get(19).copied().unwrap_or(0))
}

pub fn set_channel_air_mode(record: &mut [u8], mode: AirMode) {
    if record.len() > 19 {
        record[19] = mode as u8;
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Range {
    pub low_hz: u32,
    pub high_hz: u32,
    pub mode: AirMode,
    pub name: [u8; 7],
}

impl Range {
    pub const EMPTY: Self = Self {
        low_hz: 0,
        high_hz: 0,
        mode: AirMode::Both,
        name: [0; 7],
    };

    pub fn contains(self, hz: u32) -> bool {
        self.low_hz < self.high_hz && hz >= self.low_hz && hz <= self.high_hz
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Palette {
    pub fg: u16,
    pub bg: u16,
    pub accent: u16,
    pub alert: u16,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Policy {
    pub enforced: bool,
    /// `PIN_NONE` when the block is not PIN-protected.
    pub pin: u16,
    /// Set on a redacted read, so the programmer knows to ask without
    /// learning the PIN.
    pub pin_required: bool,
    pub theme: u8,
    pub font: u8,
    pub key_beep: u8,
    pub boot_chirp: u8,
    pub splash_mode: u8,
    pub fg: u16,
    pub bg: u16,
    pub accent: u16,
    pub splash_text: [u8; 16],
    /// 0 keeps the settings roger beep. 1..=6 selects off, roger, MDC, coin, Morse K, chirp.
    pub roger: u8,
    pub ranges: [Range; MAX_RANGES],
    pub range_count: u8,
}

impl Policy {
    pub const ABSENT: Self = Self {
        enforced: false,
        pin: PIN_NONE,
        pin_required: false,
        theme: 0,
        font: 0,
        key_beep: 0,
        boot_chirp: 0,
        splash_mode: 0,
        fg: 0xFFFF,
        bg: 0,
        accent: 0,
        splash_text: [0xFF; 16],
        roger: 0,
        ranges: [Range::EMPTY; MAX_RANGES],
        range_count: 0,
    };

    pub fn ranges(&self) -> &[Range] {
        let n = (self.range_count as usize).min(MAX_RANGES);
        &self.ranges[..n]
    }

    /// Any matching range that grants the direction allows it. Overlaps are
    /// permissive: a listen-only window must not also be covered by a window
    /// that allows transmit.
    pub fn covers(&self, hz: u32, tx: bool) -> bool {
        self.ranges().iter().any(|r| {
            r.contains(hz) && if tx { r.mode.allows_tx() } else { r.mode.allows_rx() }
        })
    }

    pub fn palette(&self) -> Option<Palette> {
        palette(self.theme, self.fg, self.bg, self.accent)
    }
}

/// `None` means "leave the firmware's built-in colours alone".
pub fn palette(theme: u8, fg: u16, bg: u16, accent: u16) -> Option<Palette> {
    const ALERT: u16 = 0xF800;
    Some(match theme {
        0 => return None,
        1 => Palette { fg: 0xFFFF, bg: 0, accent: 0xFC40, alert: ALERT },
        2 => Palette { fg: 0xFFFF, bg: 0, accent: 0x07E0, alert: ALERT },
        3 => Palette { fg: 0xFFFF, bg: 0, accent: 0x001F, alert: ALERT },
        _ => Palette { fg, bg, accent, alert: ALERT },
    })
}

pub fn pin_accepts(stored_pin: u16, presented: u16) -> bool {
    stored_pin == PIN_NONE || stored_pin == presented
}

/// Transmit is allowed only when the channel mode allows it and, if the
/// user record is enforced, a programmed range allows it. Otherwise the
/// caller’s existing lock result is used.
pub fn may_transmit(
    policy: Option<&Policy>,
    tx_hz: u32,
    channel: AirMode,
    legacy_ok: bool,
) -> bool {
    if !channel.allows_tx() || tx_hz == 0 {
        return false;
    }
    match policy {
        Some(p) if p.enforced => p.covers(tx_hz, true),
        _ => legacy_ok,
    }
}

/// Receive is allowed unless the channel is transmit-only or an enforced
/// record has no listen window covering `rx_hz`.
pub fn may_receive(policy: Option<&Policy>, rx_hz: u32, channel: AirMode) -> bool {
    if !channel.allows_rx() || rx_hz == 0 {
        return false;
    }
    match policy {
        Some(p) if p.enforced => p.covers(rx_hz, false),
        _ => true,
    }
}

pub fn crc16_xmodem(data: &[u8]) -> u16 {
    let mut crc: u16 = 0;
    for &byte in data {
        crc ^= (byte as u16) << 8;
        for _ in 0..8 {
            crc = if crc & 0x8000 != 0 {
                (crc << 1) ^ 0x1021
            } else {
                crc << 1
            };
        }
    }
    crc
}

fn put_u16(buf: &mut [u8], at: usize, v: u16) {
    buf[at..at + 2].copy_from_slice(&v.to_le_bytes());
}

fn put_u32(buf: &mut [u8], at: usize, v: u32) {
    buf[at..at + 4].copy_from_slice(&v.to_le_bytes());
}

impl Policy {
    pub fn encode(self) -> [u8; RECORD_LEN] {
        let mut buf = [0u8; RECORD_LEN];
        buf[0..4].copy_from_slice(&MAGIC);
        buf[4] = VERSION;
        buf[5] = self.enforced as u8;
        put_u16(&mut buf, 6, self.pin);
        buf[8] = self.theme.min(4);
        buf[9] = self.font.min(2);
        buf[10] = self.key_beep.min(4);
        buf[11] = self.boot_chirp.min(3);
        buf[12] = self.splash_mode.min(3);
        buf[13] = self.range_count.min(MAX_RANGES as u8);
        put_u16(&mut buf, 14, self.fg);
        put_u16(&mut buf, 16, self.bg);
        put_u16(&mut buf, 18, self.accent);
        buf[20..36].copy_from_slice(&self.splash_text);
        buf[37] = self.roger;
        let n = buf[13] as usize;
        for (i, range) in self.ranges.iter().take(n).enumerate() {
            let at = 40 + i * 16;
            put_u32(&mut buf, at, range.low_hz);
            put_u32(&mut buf, at + 4, range.high_hz);
            buf[at + 8] = range.mode as u8;
            buf[at + 9..at + 16].copy_from_slice(&range.name);
        }
        let crc = crc16_xmodem(&buf[..BODY_LEN]);
        put_u16(&mut buf, BODY_LEN, crc);
        buf
    }

    pub fn decode(buf: &[u8]) -> Option<Self> {
        if buf.len() < RECORD_LEN || buf[0..4] != MAGIC || buf[4] != VERSION {
            return None;
        }
        let expect = u16::from_le_bytes([buf[BODY_LEN], buf[BODY_LEN + 1]]);
        if crc16_xmodem(&buf[..BODY_LEN]) != expect {
            return None;
        }
        let mut ranges = [Range::EMPTY; MAX_RANGES];
        let count = (buf[13] as usize).min(MAX_RANGES);
        for (i, range) in ranges.iter_mut().take(count).enumerate() {
            let at = 40 + i * 16;
            range.low_hz = u32::from_le_bytes(buf[at..at + 4].try_into().ok()?);
            range.high_hz = u32::from_le_bytes(buf[at + 4..at + 8].try_into().ok()?);
            range.mode = AirMode::from_u8(buf[at + 8]);
            range.name = buf[at + 9..at + 16].try_into().ok()?;
        }
        let mut splash = [0u8; 16];
        splash.copy_from_slice(&buf[20..36]);
        Some(Policy {
            enforced: buf[5] != 0,
            pin: u16::from_le_bytes([buf[6], buf[7]]),
            pin_required: buf[36] != 0,
            theme: buf[8].min(4),
            font: buf[9].min(2),
            key_beep: buf[10].min(4),
            boot_chirp: buf[11].min(3),
            splash_mode: buf[12].min(3),
            fg: u16::from_le_bytes([buf[14], buf[15]]),
            bg: u16::from_le_bytes([buf[16], buf[17]]),
            accent: u16::from_le_bytes([buf[18], buf[19]]),
            splash_text: splash,
            roger: buf[37],
            ranges,
            range_count: count as u8,
        })
    }
}

/// Copy returned to the programmer. The PIN itself is wiped and the CRC is
/// rewritten; byte 36 is 1 when a PIN is set.
fn u32_at(rec: &[u8], at: usize) -> u32 {
    u32::from_le_bytes([rec[at], rec[at + 1], rec[at + 2], rec[at + 3]])
}

fn u16_at(rec: &[u8], at: usize) -> u16 {
    u16::from_le_bytes([rec[at], rec[at + 1]])
}

pub fn crc_ok(rec: &[u8]) -> bool {
    rec.len() >= RECORD_LEN
        && rec[0..4] == MAGIC
        && rec[4] == VERSION
        && crc16_xmodem(&rec[..BODY_LEN]) == u16_at(rec, BODY_LEN)
}

/// Compact transmit table. The firmware keeps this instead of the full
/// record so the decoder for names and colours stays on the host.
#[derive(Clone, Copy)]
pub struct TxTable {
    pub enforced: bool,
    pub pin: u16,
    pub count: u8,
    pub low: [u32; MAX_RANGES],
    pub high: [u32; MAX_RANGES],
    pub mode: [u8; MAX_RANGES],
}

impl TxTable {
    pub const EMPTY: Self = Self {
        enforced: false,
        pin: PIN_NONE,
        count: 0,
        low: [0; MAX_RANGES],
        high: [0; MAX_RANGES],
        mode: [0; MAX_RANGES],
    };

    pub fn from_record(rec: &[u8]) -> Self {
        if !crc_ok(rec) {
            return Self::EMPTY;
        }
        let n = (rec[13] as usize).min(MAX_RANGES);
        let mut t = Self::EMPTY;
        t.enforced = rec[5] != 0;
        t.pin = u16_at(rec, 6);
        t.count = n as u8;
        let mut i = 0;
        while i < n {
            let at = 40 + i * 16;
            t.low[i] = u32_at(rec, at);
            t.high[i] = u32_at(rec, at + 4);
            t.mode[i] = rec[at + 8];
            i += 1;
        }
        t
    }

    pub fn allows_tx(self, hz: u32) -> bool {
        let n = self.count as usize;
        let mut i = 0;
        while i < n {
            if self.low[i] < self.high[i]
                && hz >= self.low[i]
                && hz <= self.high[i]
                && self.mode[i] != AirMode::RxOnly as u8
            {
                return true;
            }
            i += 1;
        }
        false
    }
}

pub fn redact_for_read(record: &mut [u8; RECORD_LEN]) {
    if !crc_ok(record) {
        return;
    }
    let pin = u16_at(record, 6);
    if pin != PIN_NONE {
        record[6] = 0xFF;
        record[7] = 0xFF;
        record[36] = 1;
        let crc = crc16_xmodem(&record[..BODY_LEN]);
        record[BODY_LEN..BODY_LEN + 2].copy_from_slice(&crc.to_le_bytes());
    }
}

/// True when `presented` may replace the stored record.
pub fn write_authorized_record(stored: &[u8], presented: u16) -> bool {
    if !crc_ok(stored) {
        return true;
    }
    pin_accepts(u16_at(stored, 6), presented)
}

/// Colours, font, beeps and splash. Read straight from the record so the
/// firmware does not have to link the full decoder.
#[derive(Clone, Copy)]
pub struct Look {
    pub theme: u8,
    pub font: u8,
    pub key_beep: u8,
    pub boot_chirp: u8,
    pub splash_mode: u8,
    pub fg: u16,
    pub bg: u16,
    pub accent: u16,
    pub splash: [u8; 16],
}

impl Look {
    pub const STOCK: Self = Self {
        theme: 0,
        font: 0,
        key_beep: 0,
        boot_chirp: 0,
        splash_mode: 0,
        fg: 0xFFFF,
        bg: 0,
        accent: 0,
        splash: [0xFF; 16],
    };

    pub fn from_record(rec: &[u8]) -> Self {
        if !crc_ok(rec) {
            return Self::STOCK;
        }
        let mut splash = [0xFFu8; 16];
        splash.copy_from_slice(&rec[20..36]);
        Self {
            theme: rec[8].min(4),
            font: rec[9].min(2),
            key_beep: rec[10].min(4),
            boot_chirp: rec[11].min(3),
            splash_mode: rec[12].min(3),
            fg: u16_at(rec, 14),
            bg: u16_at(rec, 16),
            accent: u16_at(rec, 18),
            splash,
        }
    }
}

pub fn write_authorized(stored: Option<&Policy>, presented: u16) -> bool {
    match stored {
        Some(p) => pin_accepts(p.pin, presented),
        None => true,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Policy {
        let mut p = Policy::ABSENT;
        p.enforced = true;
        p.pin = 1234;
        p.theme = 4;
        p.font = 1;
        p.key_beep = 2;
        p.boot_chirp = 1;
        p.splash_mode = 3;
        p.fg = 0xFFFF;
        p.bg = 0x0000;
        p.accent = 0x07E0;
        p.splash_text[..4].copy_from_slice(b"TEST");
        p.range_count = 2;
        p.ranges[0] = Range {
            low_hz: 144_000_000,
            high_hz: 148_000_000,
            mode: AirMode::Both,
            name: *b"VHF2M\0\0",
        };
        p.ranges[1] = Range {
            low_hz: 430_000_000,
            high_hz: 439_999_999,
            mode: AirMode::RxOnly,
            name: *b"BELOW40",
        };
        p
    }

    #[test]
    fn roundtrip_and_pin_redaction() {
        let p = sample();
        let raw = p.encode();
        let back = Policy::decode(&raw).unwrap();
        assert!(back.enforced);
        assert_eq!(back.pin, 1234);
        assert!(!back.pin_required);
        assert_eq!(back.ranges().len(), 2);
        assert_eq!(back.ranges()[1].mode, AirMode::RxOnly);
        assert_eq!(&back.splash_text[..4], b"TEST");
        let hex: String = raw.iter().map(|b| format!("{b:02x}")).collect();
        let golden = include_str!("../../../../programmer/golden.hex").trim();
        assert_eq!(hex, golden);

        let mut redacted = raw;
        redact_for_read(&mut redacted);
        let shown = Policy::decode(&redacted).unwrap();
        assert_eq!(shown.pin, PIN_NONE);
        assert!(shown.pin_required);
        assert_eq!(shown.ranges()[0].low_hz, 144_000_000);
        assert!(write_authorized(Some(&back), 1234));
        assert!(!write_authorized(Some(&back), 0));
        assert!(write_authorized(None, 0));
    }

    #[test]
    fn bad_crc_is_absent() {
        let mut raw = sample().encode();
        raw[40] ^= 0x01;
        assert!(Policy::decode(&raw).is_none());
    }

    #[test]
    fn range_below_440_is_listen_only() {
        let p = sample();
        let below = 435_000_000;
        assert!(may_receive(Some(&p), below, AirMode::Both));
        assert!(!may_transmit(Some(&p), below, AirMode::Both, true));
        assert!(!may_receive(Some(&p), 445_000_000, AirMode::Both));
        assert!(!may_transmit(Some(&p), 445_000_000, AirMode::Both, true));
        assert!(may_transmit(Some(&p), 146_520_000, AirMode::Both, false));
    }

    #[test]
    fn channel_mode_is_enforced_even_inside_an_open_range() {
        let p = sample();
        let vhf = 146_520_000;
        assert!(!may_transmit(Some(&p), vhf, AirMode::RxOnly, true));
        assert!(may_receive(Some(&p), vhf, AirMode::RxOnly));
        assert!(may_transmit(Some(&p), vhf, AirMode::TxOnly, true));
        assert!(!may_receive(Some(&p), vhf, AirMode::TxOnly));
        assert!(!may_transmit(None, vhf, AirMode::RxOnly, true));
        assert!(may_transmit(None, vhf, AirMode::Both, true));
        assert!(!may_transmit(None, vhf, AirMode::Both, false));
    }

    #[test]
    fn absent_policy_keeps_legacy_tx_and_open_rx() {
        assert!(may_transmit(None, 146_520_000, AirMode::Both, true));
        assert!(!may_transmit(None, 146_520_000, AirMode::Both, false));
        assert!(may_receive(None, 435_000_000, AirMode::Both));
        assert!(!may_transmit(Some(&sample()), 0, AirMode::Both, true));
    }

    #[test]
    fn channel_byte_does_not_touch_band_mask() {
        let mut rec = [0u8; 32];
        rec[16] = 3;
        rec[17] = 0x05;
        rec[18] = 0xA0;
        set_channel_air_mode(&mut rec, AirMode::RxOnly);
        assert_eq!(rec[16], 3);
        assert_eq!(rec[17], 0x05);
        assert_eq!(rec[18], 0xA0);
        assert_eq!(channel_air_mode(&rec), AirMode::RxOnly);
        rec[19] = 0xFF;
        assert_eq!(channel_air_mode(&rec), AirMode::Both);
    }

    #[test]
    fn board_id_is_exact() {
        assert!(board_id_ok("5RHNRFB-YP07"));
        assert!(!board_id_ok("5RHNRFB-YP07 "));
        assert!(!board_id_ok("UV5RM-BK"));
        assert!(!board_id_ok(""));
    }

    #[test]
    fn style_bytes_roundtrip_where_the_radio_reads_them() {
        let mut p = sample();
        p.theme = 2;
        p.font = 1;
        p.key_beep = 3;
        p.boot_chirp = 2;
        p.splash_mode = 1;
        p.roger = 4;
        p.fg = 0x1234;
        p.bg = 0x0001;
        p.accent = 0x00AB;
        p.splash_text[..4].copy_from_slice(b"CALL");
        let raw = p.encode();
        assert_eq!(raw[8], 2);
        assert_eq!(raw[9], 1);
        assert_eq!(raw[10], 3);
        assert_eq!(raw[11], 2);
        assert_eq!(raw[12], 1);
        assert_eq!(raw[37], 4);
        assert_eq!(&raw[20..24], b"CALL");
        assert_eq!(u16::from_le_bytes([raw[14], raw[15]]), 0x1234);
        let back = Policy::decode(&raw).unwrap();
        assert_eq!(back.roger, 4);
        assert_eq!(back.theme, 2);
        assert_eq!(back.boot_chirp, 2);
        assert!(palette(back.theme, back.fg, back.bg, back.accent).unwrap().accent == 0x07E0);
    }

    #[test]
    fn classic_theme_does_not_override_colours() {
        assert!(palette(0, 1, 2, 3).is_none());
        let custom = palette(4, 0xFFFF, 0, 0x001F).unwrap();
        assert_eq!(custom.accent, 0x001F);
        assert_eq!(palette(2, 0, 0, 0).unwrap().accent, 0x07E0);
    }

    #[test]
    fn compact_table_matches_full_decision() {
        let p = sample();
        let raw = p.encode();
        let table = TxTable::from_record(&raw);
        assert!(table.enforced);
        assert_eq!(table.pin, 1234);
        assert!(table.allows_tx(146_520_000));
        assert!(!table.allows_tx(435_000_000));
        assert!(crc_ok(&raw));
        assert!(write_authorized_record(&raw, 1234));
        assert!(!write_authorized_record(&raw, 9999));
        let blank = [0xFFu8; RECORD_LEN];
        assert!(write_authorized_record(&blank, 0));
        let _ = blank;
    }

    #[test]
    fn enforced_empty_list_blocks_everything() {
        let mut p = Policy::ABSENT;
        p.enforced = true;
        assert!(!may_transmit(Some(&p), 146_520_000, AirMode::Both, true));
        assert!(!may_receive(Some(&p), 146_520_000, AirMode::Both));
    }
}
