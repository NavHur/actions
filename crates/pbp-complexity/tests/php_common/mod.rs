//! Run `pbp-complexity php` and read its report.

use std::collections::BTreeMap;
use std::path::Path;
use std::process::Command;

use serde_json::Value;

/// (cognitive, cyclomatic) keyed by (name, line); cognitive is None where the scorer leaves it out.
pub type Scores = BTreeMap<(String, u64), (Option<u64>, u64)>;

pub fn run(path: &Path) -> Value {
    let output = Command::new(env!("CARGO_BIN_EXE_pbp-complexity"))
        .arg("php")
        .arg(path)
        .output()
        .expect("run pbp-complexity");
    assert!(output.status.success(), "{output:?}");
    let report: Value = serde_json::from_slice(&output.stdout).expect("JSON report");
    report[path.to_str().unwrap()].clone()
}

/// Write `source` to a scratch file named for the test, and report on it.
pub fn analyze(test: &str, source: &str) -> Value {
    let directory = std::env::temp_dir().join(format!("pbp-php-{}", std::process::id()));
    std::fs::create_dir_all(&directory).unwrap();
    let path = directory.join(format!("{test}.php"));
    std::fs::write(&path, source).unwrap();
    run(&path)
}

pub fn scores(report: &Value) -> Scores {
    let functions = report
        .as_array()
        .unwrap_or_else(|| panic!("not rejected: {report}"));
    let rows: Scores = functions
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
        .collect();
    assert_eq!(rows.len(), functions.len(), "rows share a key: {report}");
    rows
}

pub fn expected(rows: &[(&str, u64, Option<u64>, u64)]) -> Scores {
    rows.iter()
        .map(|&(name, line, cognitive, cyclomatic)| {
            ((name.to_owned(), line), (cognitive, cyclomatic))
        })
        .collect()
}
