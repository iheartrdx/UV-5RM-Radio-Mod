//! Theme, font, splash text, and tones loaded from the policy record in
//! external flash. The glyph bitmaps stay the ones already linked for the
//! menus. Only this small state and a few colour lookups are new.

use embedded_graphics::pixelcolor::{raw::RawU16, Rgb565};

#[derive(Clone, Copy)]
struct Live {
    theme: u8,
    font: u8,
    splash_mode: u8,
    boot_chirp: u8,
    /// 0 = leave the settings roger beep alone. 1..=6 selects off/roger/mdc/coin/morse/chirp.
    roger: u8,
    fg: Rgb565,
    bg: Rgb565,
    accent: Rgb565,
    alert: Rgb565,
    splash: [u8; 16],
}

impl Live {
    const fn blank() -> Self {
        Self {
            theme: 0,
            font: 0,
            splash_mode: 0,
            boot_chirp: 0,
            roger: 0,
            fg: Rgb565::new(0, 0, 0),
            bg: Rgb565::new(0, 0, 0),
            accent: Rgb565::new(0, 0, 0),
            alert: Rgb565::new(0, 0, 0),
            splash: [0; 16],
        }
    }
}

// All-zero so the linker keeps it in RAM, not in the 60 KB image.
static mut LIVE: Live = Live::blank();

fn rgb(v: u16) -> Rgb565 {
    Rgb565::from(RawU16::new(v))
}

fn u16_at(rec: &[u8], at: usize) -> u16 {
    u16::from_le_bytes([rec[at], rec[at + 1]])
}

/// Bytes match `uv5rm_policy`: theme 8, font 9, beep 10, chirp 11, splash mode 12,
/// colours 14..20, splash text 20..36, roger override at 37.
pub fn install_record(rec: &[u8]) {
    let mut live = Live::blank();
    if rec.len() >= 176 && rec[0..4] == *b"U5PL" && rec[4] == 1 {
        let crc = crate::hal::wear_leveled::crc16_xmodem(&rec[..168]);
        let stored = u16_at(rec, 168);
        if crc == stored {
            live.font = rec[9].min(2);
            live.boot_chirp = rec[11].min(3);
            live.splash_mode = rec[12].min(3);
            live.roger = rec[37];
            live.splash.copy_from_slice(&rec[20..36]);
            live.theme = rec[8].min(4);
            if live.theme != 0 {
                let (fg, bg, accent) = match live.theme {
                    1 => (0xFFFF, 0x0000, 0xFC40),
                    2 => (0xFFFF, 0x0000, 0x07E0),
                    3 => (0xFFFF, 0x0000, 0x001F),
                    _ => (u16_at(rec, 14), u16_at(rec, 16), u16_at(rec, 18)),
                };
                live.fg = rgb(fg);
                live.bg = rgb(bg);
                live.accent = rgb(accent);
                live.alert = rgb(0xF800);
            }
        }
    }
    cortex_m::interrupt::free(|_| unsafe {
        core::ptr::write(core::ptr::addr_of_mut!(LIVE), live);
    });
}

fn live() -> Live {
    cortex_m::interrupt::free(|_| unsafe { core::ptr::read(core::ptr::addr_of!(LIVE)) })
}

pub fn themed() -> bool {
    live().theme != 0
}

pub fn fg() -> Rgb565 {
    live().fg
}

pub fn bg() -> Rgb565 {
    live().bg
}

pub fn accent() -> Rgb565 {
    live().accent
}

pub fn alert() -> Rgb565 {
    live().alert
}

/// 0 normal (9x18 names), 1 compact (6x10), 2 heavy boot titles.
pub fn font() -> u8 {
    live().font
}

pub fn splash_mode() -> u8 {
    live().splash_mode
}

pub fn boot_chirp() -> u8 {
    live().boot_chirp
}

/// `Some(0..=5)` when the style block overrides the settings roger beep.
pub fn roger_override() -> Option<u8> {
    match live().roger {
        1..=6 => Some(live().roger - 1),
        _ => None,
    }
}

pub fn splash_text() -> [u8; 16] {
    live().splash
}
