//! Run `pbp-complexity rust` and read its report.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicUsize, Ordering};

use serde_json::Value;

/// (cognitive, cyclomatic) keyed by (name, line); cognitive is None for nested functions.
pub type Scores = BTreeMap<(String, u64), (Option<u64>, u64)>;

pub fn run(path: &Path) -> Value {
    let output = Command::new(env!("CARGO_BIN_EXE_pbp-complexity"))
        .arg("rust")
        .arg(path)
        .output()
        .expect("run pbp-complexity");
    assert!(output.status.success(), "{output:?}");
    let report: Value = serde_json::from_slice(&output.stdout).expect("JSON report");
    report[path.to_str().unwrap()].clone()
}

/// Write `source` to a scratch file named for the test (`src/x` for a module of a crate), and report on it.
pub fn analyze(test: &str, source: &str) -> Value {
    run(&scratch(test, source))
}

/// Write `source` to a new scratch file named for the test, in a package of its own so that a `src` above
/// the temp directory is not taken for its source root.
pub fn scratch(test: &str, source: &str) -> PathBuf {
    static CALLS: AtomicUsize = AtomicUsize::new(0);
    let call = CALLS.fetch_add(1, Ordering::Relaxed);
    let directory = std::env::temp_dir().join(format!("pbp-rust-{}-{call}", std::process::id()));
    let path = directory.join(format!("{test}.rs"));
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    std::fs::write(&path, source).unwrap();
    std::fs::write(directory.join("Cargo.toml"), "").unwrap();
    path
}

pub fn scores(report: &Value) -> Scores {
    let functions = report
        .as_array()
        .unwrap_or_else(|| panic!("not rejected: {report}"));
    functions
        .iter()
        .map(|function| {
            let key = (
                function["name"].as_str().unwrap().to_owned(),
                function["line"].as_u64().unwrap(),
            );
            let value = (
                function["cognitive"].as_u64(),
                function["cyclomatic"].as_u64().unwrap(),
            );
            (key, value)
        })
        .collect()
}

pub fn expected(rows: &[(&str, u64, Option<u64>, u64)]) -> Scores {
    rows.iter()
        .map(|&(name, line, cognitive, cyclomatic)| {
            ((name.to_owned(), line), (cognitive, cyclomatic))
        })
        .collect()
}
