/// Formal JSON output contract version for CLI, SDK, and WASM machine-readable reports.
pub const JSON_SCHEMA_VERSION: &str = "2.1";

pub fn default_json_schema_version() -> String {
    JSON_SCHEMA_VERSION.to_string()
}

pub mod ast;
pub mod parser;
pub mod spatial;
pub mod qto;
pub mod cost;
pub mod compliance;
pub mod diagnostics;
pub mod step_writer;
pub mod ir;
pub mod diff;
pub mod calc;
pub mod spec;
pub mod ifc_import;

pub use ast::*;
pub use parser::*;
pub use spatial::*;
pub use qto::*;
pub use cost::*;
pub use compliance::*;
pub use diagnostics::*;
pub use step_writer::*;
pub use ir::*;
pub use diff::*;
pub use calc::*;
pub use spec::*;
pub use ifc_import::*;
