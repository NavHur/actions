//! Score Python, PHP, or Rust functions for pedro-best-practices' measure_complexity.py.
//!
//! Usage: pbp-complexity (python|php|rust) FILE...   (prints JSON)
//!
//! Prints {path: [function] or {"error": message}} in argument order, a file that does not read or parse
//! carrying its error instead of its functions. See scorer.rs for the metrics and each language module for
//! its mappings.

use std::path::Path;
use std::process::ExitCode;

use serde_json::{Map, Value, json};

use pbp_complexity::{php, python, rust, scorer::Function};

/// Score the source read from a path.
type Analyze = fn(&str, &Path) -> Result<Vec<Function>, String>;

fn analyzer(language: &str) -> Option<Analyze> {
    match language {
        "python" => Some(|source, _| python::analyze(source)),
        "php" => Some(|source, _| php::analyze(source)),
        "rust" => Some(rust::analyze),
        _ => None,
    }
}

fn measure(analyze: Analyze, path: &str) -> Value {
    let scored = std::fs::read(path)
        .map_err(|error| format!("OSError: {error}"))
        .and_then(|bytes| {
            String::from_utf8(bytes).map_err(|error| format!("UnicodeDecodeError: {error}"))
        })
        .and_then(|source| analyze(&source, Path::new(path)));
    match scored {
        Ok(functions) => json!(functions),
        Err(message) => json!({ "error": message }),
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let Some((language, paths)) = args.split_first() else {
        eprintln!("usage: pbp-complexity (python|php|rust) FILE...");
        return ExitCode::from(2);
    };
    let Some(analyze) = analyzer(language) else {
        eprintln!("pbp-complexity: unknown language {language:?}; expected python, php, or rust");
        return ExitCode::from(2);
    };
    let report: Map<String, Value> = paths
        .iter()
        .map(|path| (path.clone(), measure(analyze, path)))
        .collect();
    println!("{}", Value::Object(report));
    ExitCode::SUCCESS
}
