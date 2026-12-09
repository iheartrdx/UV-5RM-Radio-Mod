//! Transmit gate. With `user_policy` a compact copy of the user's ranges
//! is checked in the TX path. Without it, transmit follows the legacy lock.

#[cfg(feature = "user_policy")]
use uv5rm_policy::TxTable;

#[derive(Clone, Copy)]
pub struct Gate {
    #[cfg(feature = "user_policy")]
    table: TxTable,
    #[cfg(feature = "user_policy")]
    channel: u8,
}

impl Gate {
    pub const fn inactive() -> Self {
        Self {
            #[cfg(feature = "user_policy")]
            table: TxTable::EMPTY,
            #[cfg(feature = "user_policy")]
            channel: 0,
        }
    }

    #[cfg(feature = "user_policy")]
    pub fn set_table(&mut self, table: TxTable) {
        self.table = table;
    }

    #[cfg(feature = "user_policy")]
    pub fn set_channel_mode(&mut self, mode: u8) {
        self.channel = mode;
    }

    /// Receive-only channel (1) or transmit-only channel (2).
    #[cfg(feature = "user_policy")]
    pub fn channel_mode(&self) -> u8 {
        self.channel
    }

    pub fn allow_tx(&self, tx_hz: u32, legacy_ok: bool) -> bool {
        #[cfg(feature = "user_policy")]
        {
            if self.channel == 1 || tx_hz == 0 {
                return false;
            }
            if self.table.enforced {
                return self.table.allows_tx(tx_hz);
            }
        }
        #[cfg(not(feature = "user_policy"))]
        let _ = tx_hz;
        legacy_ok
    }
}

/// Parse a stored record with the firmware's own CRC so the host decoder
/// is not linked into the radio.
#[cfg(feature = "user_policy")]
pub(crate) fn table_from_record(rec: &[u8]) -> (TxTable, u8) {
    let mut table = TxTable::EMPTY;
    if rec.len() < uv5rm_policy::RECORD_LEN || rec[0..4] != *b"U5PL" || rec[4] != 1 {
        return (table, 0);
    }
    let crc = crate::hal::wear_leveled::crc16_xmodem(&rec[..uv5rm_policy::BODY_LEN]);
    let stored = u16::from_le_bytes([
        rec[uv5rm_policy::BODY_LEN],
        rec[uv5rm_policy::BODY_LEN + 1],
    ]);
    if crc != stored {
        return (table, 0);
    }
    table.enforced = rec[5] != 0;
    table.pin = u16::from_le_bytes([rec[6], rec[7]]);
    let n = (rec[13] as usize).min(uv5rm_policy::MAX_RANGES);
    table.count = n as u8;
    let mut i = 0;
    while i < n {
        let at = 40 + i * 16;
        table.low[i] = u32::from_le_bytes([rec[at], rec[at + 1], rec[at + 2], rec[at + 3]]);
        table.high[i] =
            u32::from_le_bytes([rec[at + 4], rec[at + 5], rec[at + 6], rec[at + 7]]);
        table.mode[i] = rec[at + 8];
        i += 1;
    }
    let beep = if rec[10] <= 4 { rec[10] } else { 0 };
    (table, beep)
}

#[cfg(feature = "user_policy")]
pub(crate) fn seal_record(record: &mut [u8]) {
    let crc = crate::hal::wear_leveled::crc16_xmodem(&record[..uv5rm_policy::BODY_LEN]);
    record[uv5rm_policy::BODY_LEN..uv5rm_policy::BODY_LEN + 2]
        .copy_from_slice(&crc.to_le_bytes());
}
