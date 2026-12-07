use crate::qto::{calculate_qto, QtoSummary};
use crate::spatial::ResolvedManifest;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct IntermediateRepresentation {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub ir_version: String,
    pub project_name: String,
    pub storeys: Vec<crate::ast::Storey>,
    pub resolved: ResolvedManifest,
    pub qto: QtoSummary,
}

pub fn to_intermediate_representation(resolved: &ResolvedManifest) -> IntermediateRepresentation {
    let qto = calculate_qto(resolved);
    IntermediateRepresentation {
        schema_version: crate::default_json_schema_version(),
        ir_version: "1.0.0".to_string(),
        project_name: resolved.project_name.clone(),
        storeys: resolved.storeys.clone(),
        resolved: resolved.clone(),
        qto,
    }
}

pub fn to_json_ir_string(resolved: &ResolvedManifest, pretty: bool) -> Result<String, serde_json::Error> {
    let ir = to_intermediate_representation(resolved);
    if pretty {
        serde_json::to_string_pretty(&ir)
    } else {
        serde_json::to_string(&ir)
    }
}
