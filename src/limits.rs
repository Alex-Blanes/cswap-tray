//! Limits Claude Code has already hit, read from its own transcripts.
//!
//! `cswap` can stay at 99% for minutes after an account is spent, because the
//! usage API throttles it, and auto-switch at 100% would never fire. Claude
//! Code does write the refusal down, with the window and its reset time; that
//! time is what tells the account. Same rule as `scripts/cswap-preferida`.

use crate::cswap::{Account, Win, epoch_of, now_epoch};
use serde::Deserialize;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

/// How far back the first pass looks: the length of the short window.
const LOOKBACK: Duration = Duration::from_secs(5 * 3600);
/// Transcripts run to hundreds of MB, and the notice is near the end.
const TAIL: u64 = 1 << 20;

pub struct Limits {
    root: PathBuf,
    since: SystemTime,
    /// Kept until they reset, so the tray does not go back to a spent account.
    hits: Vec<(Win, i64)>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Entry {
    error: String,
    quota_limits: Quota,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Quota {
    status: String,
    rate_limit_type: String,
    resets_at: f64,
}

impl Limits {
    pub fn new() -> Self {
        let home = std::env::var("USERPROFILE").unwrap_or_default();
        Self::at(PathBuf::from(home).join(".claude/projects"))
    }

    fn at(root: PathBuf) -> Self {
        Limits { root, since: SystemTime::now() - LOOKBACK, hits: Vec::new() }
    }

    /// Reads what is new and sets to 100% every window Claude Code reported.
    ///
    /// shortcut: two accounts resetting at the same time would both count as
    /// spent, and nothing would switch; if it ever happens, record which one
    /// was active when the notice was seen.
    pub fn apply(&mut self, accounts: &mut [Account]) {
        let now = SystemTime::now();
        scan(&self.root, self.since, &mut self.hits);
        self.since = now;
        self.hits.retain(|h| h.1 > now_epoch());
        for acc in accounts {
            for &(win, reset) in &self.hits {
                let Some(w) = acc.window_mut(win) else { continue };
                let resets = w.resets_at.as_deref().and_then(epoch_of);
                if resets.is_some_and(|t| (t - reset).abs() < 60) {
                    w.pct = Some(100.0);
                }
            }
        }
    }
}

fn scan(dir: &Path, since: SystemTime, hits: &mut Vec<(Win, i64)>) {
    let Ok(entries) = std::fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let path = entry.path();
        if entry.file_type().is_ok_and(|t| t.is_dir()) {
            scan(&path, since, hits);
        } else if path.extension().is_some_and(|e| e == "jsonl")
            && entry.metadata().and_then(|m| m.modified()).is_ok_and(|t| t >= since)
        {
            for hit in tail(&path).unwrap_or_default().lines().filter_map(notice) {
                if !hits.contains(&hit) {
                    hits.push(hit);
                }
            }
        }
    }
}

fn tail(path: &Path) -> std::io::Result<String> {
    let mut file = std::fs::File::open(path)?;
    let len = file.metadata()?.len();
    file.seek(SeekFrom::Start(len.saturating_sub(TAIL)))?;
    let mut buf = Vec::new();
    file.read_to_end(&mut buf)?;
    Ok(String::from_utf8_lossy(&buf).into_owned())
}

/// The window and reset time of a limit notice. Only a top-level `error`
/// counts: a conversation that quotes one is not a notice.
fn notice(line: &str) -> Option<(Win, i64)> {
    if !line.contains("\"rate_limit\"") {
        return None;
    }
    let entry: Entry = serde_json::from_str(line).ok()?;
    let quota = entry.quota_limits;
    if entry.error != "rate_limit" || quota.status != "rejected" {
        return None;
    }
    let win = match quota.rate_limit_type.as_str() {
        "five_hour" => Win::FiveHour,
        "seven_day" => Win::SevenDay,
        _ => return None,
    };
    Some((win, quota.resets_at as i64))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{auto, config::AutoCfg};

    const RESET: i64 = 4_102_444_800; // 2100-01-01T00:00:00Z

    fn line(kind: &str, reset: i64) -> String {
        format!(
            r#"{{"error":"rate_limit","quotaLimits":{{"status":"rejected","rateLimitType":"{kind}","resetsAt":{reset}}}}}"#
        )
    }

    fn accounts(pct: f32, active: u32) -> Vec<Account> {
        serde_json::from_str(&format!(
            r#"[{{"number":1,"email":"p@x.com","active":{},"usageStatus":"ok","usage":{{
                  "fiveHour":{{"pct":{pct},"resetsAt":"2100-01-01T00:00:00.4+00:00"}},"sevenDay":{{"pct":49.0}}}}}},
                {{"number":2,"email":"w@x.com","active":{},"usageStatus":"ok","usage":{{
                  "fiveHour":{{"pct":5.0,"resetsAt":"2100-01-01T03:00:00Z"}},"sevenDay":{{"pct":11.0}}}}}}]"#,
            active == 1,
            active == 2,
        ))
        .unwrap()
    }

    #[test]
    fn a_notice_in_a_transcript_spends_the_account_cswap_shows_at_99() {
        let root = std::env::temp_dir().join(format!("cswap-tray-limits-{}", std::process::id()));
        std::fs::create_dir_all(root.join("project/subagents")).unwrap();
        let quoted = serde_json::json!({ "toolUseResult": line("seven_day", RESET) }).to_string();
        let text = ["\"rate_limit\"} cut line", r#"{"error":"rate_limit"}"#, &quoted, &line("five_hour", RESET)];
        std::fs::write(root.join("project/subagents/s.jsonl"), text.join("\n")).unwrap();

        let cfg = AutoCfg {
            enabled: true,
            preferred: Some("p@x.com".into()),
            switch_at_pct: 100.0,
            return_below_pct: 80.0,
            cooldown_seconds: 300,
        };
        let mut limits = Limits::at(root.clone());
        let mut accs = accounts(99.0, 1);
        assert_eq!(auto::decide(&cfg, &accs), None);
        limits.apply(&mut accs);
        assert_eq!(auto::decide(&cfg, &accs), Some(2));
        assert_eq!(accs[1].binding_pct(), Some(11.0));

        // It is remembered without the file: a low, stale reading must not
        // send the tray back before the window resets.
        std::fs::remove_dir_all(&root).unwrap();
        let mut accs = accounts(60.0, 2);
        assert_eq!(auto::decide(&cfg, &accs), Some(1));
        limits.apply(&mut accs);
        assert_eq!(auto::decide(&cfg, &accs), None);
    }

    #[test]
    fn only_the_two_account_windows_count() {
        assert_eq!(notice(&line("five_hour", 7)), Some((Win::FiveHour, 7)));
        assert_eq!(notice(&line("seven_day", 7)), Some((Win::SevenDay, 7)));
        assert_eq!(notice(&line("seven_day_opus", 7)), None);
        assert_eq!(notice(&line("five_hour", 7).replace("rejected", "allowed")), None);
    }

    #[test]
    fn a_notice_past_its_reset_is_dropped() {
        let mut limits = Limits::at(PathBuf::from("does-not-exist"));
        limits.hits = vec![(Win::FiveHour, 1), (Win::FiveHour, RESET)];
        limits.apply(&mut []);
        assert_eq!(limits.hits, [(Win::FiveHour, RESET)]);
    }
}
