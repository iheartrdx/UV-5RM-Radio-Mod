//! Colours, font size, and splash text from the user policy block.
//! Theme 0 leaves every built-in colour alone.

use embedded_graphics::pixelcolor::{raw::RawU16, Rgb565};
use uv5rm_policy::Look;

#[derive(Clone, Copy)]
struct Live {
    theme: u8,
    font: u8,
    splash_mode: u8,
    fg: Rgb565,
    bg: Rgb565,
    accent: Rgb565,
    alert: Rgb565,
    splash: [u8; 16],
}

impl Live {
    const STOCK: Self = Self {
        theme: 0,
        font: 0,
        splash_mode: 0,
        fg: Rgb565::new(31, 63, 31),
        bg: Rgb565::new(0, 0, 0),
        accent: Rgb565::new(0, 55, 28),
        alert: Rgb565::new(31, 8, 4),
        splash: [0xFF; 16],
    };
}

static mut LIVE: Live = Live::STOCK;

fn rgb(v: u16) -> Rgb565 {
    Rgb565::from(RawU16::new(v))
}

pub fn install(look: &Look) {
    let mut live = Live::STOCK;
    live.font = look.font;
    live.splash_mode = look.splash_mode;
    live.splash = look.splash;
    if let Some(p) = uv5rm_policy::palette(look.theme, look.fg, look.bg, look.accent) {
        live.theme = look.theme;
        live.fg = rgb(p.fg);
        live.bg = rgb(p.bg);
        live.accent = rgb(p.accent);
        live.alert = rgb(p.alert);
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

/// 0 mixed, 1 compact (6x10), 2 heavy boot titles.
pub fn font() -> u8 {
    live().font
}

pub fn splash_mode() -> u8 {
    live().splash_mode
}

pub fn splash_text() -> [u8; 16] {
    live().splash
}
