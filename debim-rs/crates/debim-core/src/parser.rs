use crate::ast::ProjectManifest;
#[cfg(feature = "native")]
use std::fs::File;
#[cfg(feature = "native")]
use std::io::Read;
#[cfg(feature = "native")]
use std::path::Path;
use thiserror::Error;
#[cfg(feature = "native")]
use walkdir::WalkDir;

#[derive(Error, Debug)]
pub enum ParserError {
    #[error("I/O error reading manifest: {0}")]
    Io(#[from] std::io::Error),
    #[error("YAML deserialization error: {0}")]
    Yaml(#[from] serde_yaml::Error),
    #[error("JSON deserialization error: {0}")]
    Json(#[from] serde_json::Error),
    #[error("Missing or invalid project section in manifest: {0}")]
    Validation(String),
}

/// Parses a `.debim` YAML or JSON string directly from memory (WASM-safe).
pub fn parse_manifest_str(contents: &str) -> Result<ProjectManifest, ParserError> {
    let trimmed = contents.trim_start();
    if trimmed.starts_with('{') {
        Ok(serde_json::from_str(contents)?)
    } else {
        Ok(serde_yaml::from_str(contents)?)
    }
}

/// Loads a `.debim` or `project.yaml` manifest from disk and resolves `includes`.
#[cfg(feature = "native")]
pub fn load_manifest<P: AsRef<Path>>(path: P) -> Result<ProjectManifest, ParserError> {
    let path = path.as_ref();
    let mut file = File::open(path)?;
    let mut contents = String::new();
    file.read_to_string(&mut contents)?;

    let mut manifest: ProjectManifest = if path.extension().and_then(|s| s.to_str()) == Some("json") {
        serde_json::from_str(&contents)?
    } else {
        serde_yaml::from_str(&contents)?
    };

    // Process includes if present
    if let Some(includes) = &manifest.includes {
        let parent_dir = path.parent().unwrap_or_else(|| Path::new("."));
        let mut included_elements = Vec::new();

        for pattern in includes {
            // Simple glob-like scanner for subfiles
            let is_recursive = pattern.contains("**");
            let clean_dir = pattern.split('*').next().unwrap_or("").trim_end_matches('/');
            let target_dir = parent_dir.join(clean_dir);

            if target_dir.exists() && target_dir.is_dir() {
                let max_depth = if is_recursive { 10 } else { 1 };
                for entry in WalkDir::new(&target_dir).max_depth(max_depth).into_iter().filter_map(|e| e.ok()) {
                    let p = entry.path();
                    if p.is_file() {
                        let ext = p.extension().and_then(|e| e.to_str()).unwrap_or("");
                        if ext == "yaml" || ext == "yml" || ext == "debim" || ext == "json" {
                            if let Ok(mut sub_file) = File::open(p) {
                                let mut sub_content = String::new();
                                if sub_file.read_to_string(&mut sub_content).is_ok() {
                                    if let Ok(elems) = serde_yaml::from_str::<Vec<crate::ast::Element>>(&sub_content) {
                                        included_elements.extend(elems);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        if !included_elements.is_empty() {
            manifest.elements.extend(included_elements);
        }
    }

    Ok(manifest)
}
