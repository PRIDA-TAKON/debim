//! # `debim-core`
//!
//! Pure Rust declarative BIM (Building-as-Code) engine providing `.debim` YAML parsing,
//! spatial grid resolution, diagnostics, QTO/BOQ, native IFC4 STEP compilation,
//! building-code compliance auditing, semantic diffing, and fast-path IFC importing.
//!
//! ## Example
//! ```rust
//! use debim_core::{resolve_manifest, validate_yaml_str, ProjectManifest};
//!
//! let yaml = r#"
//! project: { id: P-1, name: Demo }
//! spatial_structure:
//!   storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.5 }]
//! grids:
//!   axes_x: { A: 0.0, B: 6.0 }
//!   axes_y: { "1": 0.0, "2": 4.0 }
//! elements:
//!   - class: IfcColumn
//!     tag: C1
//!     profile: { shape: BOX, width: 0.4, depth: 0.4 }
//!     placement: { grid: ["A", "1"], base_storey: L1 }
//! "#;
//!
//! let report = validate_yaml_str(yaml, false);
//! assert!(report.valid);
//! let manifest: ProjectManifest = serde_yaml::from_str(yaml).unwrap();
//! let resolved = resolve_manifest(&manifest);
//! assert_eq!(resolved.columns.len(), 1);
//! ```

/// Formal JSON output contract version for CLI, SDK, and WASM machine-readable reports.
pub const JSON_SCHEMA_VERSION: &str = "2.1";

pub fn default_json_schema_version() -> String {
    JSON_SCHEMA_VERSION.to_string()
}

pub mod ast;
pub mod geom2d;
pub mod parser;
pub mod spatial;
pub mod diagnostics;
pub mod physics;
pub mod space_to_walls;
pub mod framing;
pub mod dxf_reader;
pub mod ifc4x3;

#[cfg(feature = "qto")]
pub mod qto;
#[cfg(feature = "qto")]
pub mod cost;
#[cfg(feature = "qto")]
pub mod ir;
#[cfg(feature = "compliance")]
pub mod compliance;
#[cfg(feature = "step-writer")]
pub mod step_writer;
#[cfg(feature = "dxf-writer")]
pub mod dxf_writer;
#[cfg(feature = "diff")]
pub mod diff;
#[cfg(feature = "calc")]
pub mod calc;
#[cfg(feature = "spec")]
pub mod spec;
#[cfg(feature = "ifc-import")]
pub mod ifc_import;

pub use ast::*;
pub use geom2d::*;
pub use parser::*;
pub use spatial::*;
pub use diagnostics::*;
pub use physics::*;
pub use space_to_walls::*;
pub use framing::*;
pub use dxf_reader::*;
pub use ifc4x3::*;

#[cfg(feature = "qto")]
pub use qto::*;
#[cfg(feature = "qto")]
pub use cost::*;
#[cfg(feature = "qto")]
pub use ir::*;
#[cfg(feature = "compliance")]
pub use compliance::*;
#[cfg(feature = "step-writer")]
pub use step_writer::*;
#[cfg(feature = "dxf-writer")]
pub use dxf_writer::*;
#[cfg(feature = "diff")]
pub use diff::*;
#[cfg(feature = "calc")]
pub use calc::*;
#[cfg(feature = "spec")]
pub use spec::*;
#[cfg(feature = "ifc-import")]
pub use ifc_import::*;
