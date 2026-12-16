use crate::ast::{Grids, ProjectManifest};
use crate::spatial::{calc_shoelace_area, expand_manifest, resolve_point2d};
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};

const KNOWN_ELEMENT_CLASSES: &[&str] = &[
    "IfcColumn",
    "IfcBeam",
    "IfcWall",
    "IfcCurtainWall",
    "IfcSlab",
    "IfcSpace",
    "IfcRoof",
    "IfcStair",
    "IfcDoor",
    "IfcWindow",
    "IfcFooting",
    "IfcCovering",
    "IfcFurniture",
    "IfcFurnishingElement",
    "IfcBuildingElementProxy",
    "IfcGeographicElement",
    "IfcMember",
    "IfcStairFlight",
    "IfcRamp",
    "IfcRailing",
    "IfcPlate",
    "IfcChimney",
    "IfcPipeSegment",
    "IfcCableCarrierSegment",
    "IfcDuctSegment",
    "IfcSanitaryTerminal",
    "IfcWasteTerminal",
    "IfcDistributionBoard",
    "IfcElectricDistributionBoard",
    "IfcLightFixture",
    "IfcSwitchingDevice",
    "IfcOutlet",
    "IfcAirTerminal",
    "IfcDamper",
    "IfcFlowController",
    "IfcUnitaryEquipment",
    "IfcDistributionFlowElement",
    "IfcDistributionChamberElement",
    "IfcEnergyConversionDevice",
    "IfcFlowMovingDevice",
    "IfcEarthworksElement",
    "IfcEarthworksCut",
    "IfcEarthworksFill",
    "IfcGeotechnicalStratum",
    "IfcSoil",
    "IfcRetainingWall",
    "IfcAlignment",
    "IfcRoad",
    "IfcPavement",
    "IfcKerb",
    "IfcImpactProtectionDevice",
    "IfcBridge",
    "IfcRailway",
    "IfcRailwayPart",
    "IfcTrackElement",
    "IfcBridgePart",
    "IfcBearing",
    "IfcDiscreteAccessory",
    "IfcMarineFacility",
    "IfcMarinePart",
    "IfcMooringDevice",
    "IfcNavigationElement",
    "IfcFacilityPart",
    "IfcRoadPart",
    "IfcCustomElement",
    "IfcDistributionChamber",
    // IFC4 Distribution / MEP classes (parity with schema.py IFC4_DISTRIBUTION_CLASSES)
    "IfcActuator",
    "IfcAirTerminalBox",
    "IfcAirToAirHeatRecovery",
    "IfcAlarm",
    "IfcAudioVisualAppliance",
    "IfcBoiler",
    "IfcBurner",
    "IfcCableCarrierFitting",
    "IfcCableFitting",
    "IfcCableSegment",
    "IfcChiller",
    "IfcCoil",
    "IfcCommunicationsAppliance",
    "IfcCompressor",
    "IfcCondenser",
    "IfcController",
    "IfcCooledBeam",
    "IfcCoolingTower",
    "IfcDuctFitting",
    "IfcDuctSilencer",
    "IfcElectricAppliance",
    "IfcElectricFlowStorageDevice",
    "IfcElectricGenerator",
    "IfcElectricMotor",
    "IfcElectricTimeControl",
    "IfcEngine",
    "IfcEvaporativeCooler",
    "IfcEvaporator",
    "IfcFan",
    "IfcFilter",
    "IfcFireSuppressionTerminal",
    "IfcFlowInstrument",
    "IfcFlowMeter",
    "IfcHeatExchanger",
    "IfcHumidifier",
    "IfcInterceptor",
    "IfcJunctionBox",
    "IfcLamp",
    "IfcMedicalDevice",
    "IfcMotorConnection",
    "IfcPipeFitting",
    "IfcProtectiveDevice",
    "IfcProtectiveDeviceTrippingUnit",
    "IfcPump",
    "IfcSensor",
    "IfcSolarDevice",
    "IfcSpaceHeater",
    "IfcStackTerminal",
    "IfcTank",
    "IfcTransformer",
    "IfcTubeBundle",
    "IfcUnitaryControlElement",
    "IfcValve",
    "IfcDistributionControlElement",
    "IfcDistributionElement",
    "IfcFlowFitting",
    "IfcFlowSegment",
    "IfcFlowStorageDevice",
    "IfcFlowTerminal",
    "IfcFlowTreatmentDevice",
    "ComponentInstance",
    "Component",
    "IfcElementAssembly",
];

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum DiagnosticLevel {
    Error,
    Warning,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Diagnostic {
    pub code: String,
    pub level: DiagnosticLevel,
    pub element: Option<String>,
    pub field: String,
    pub message: String,
    pub hint: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub suggestion: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub line: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub column: Option<usize>,
}

impl Diagnostic {
    fn new(
        code: impl Into<String>,
        level: DiagnosticLevel,
        element: Option<String>,
        field: impl Into<String>,
        message: impl Into<String>,
        hint: impl Into<String>,
    ) -> Self {
        Self {
            code: code.into(),
            level,
            element,
            field: field.into(),
            message: message.into(),
            hint: hint.into(),
            suggestion: None,
            line: None,
            column: None,
        }
    }

    fn with_suggestion(mut self, suggestion: Option<String>) -> Self {
        self.suggestion = suggestion;
        self
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ValidationReport {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub valid: bool,
    #[serde(default)]
    pub strict: bool,
    pub error_count: usize,
    pub warning_count: usize,
    pub diagnostics: Vec<Diagnostic>,
}

fn sorted_keys(map: &HashMap<String, f64>) -> Vec<String> {
    let mut keys: Vec<String> = map.keys().cloned().collect();
    keys.sort();
    keys
}

/// Computes Levenshtein edit distance for "Did you mean ...?" compiler suggestions.
fn levenshtein(a: &str, b: &str) -> usize {
    let a_chars: Vec<char> = a.to_lowercase().chars().collect();
    let b_chars: Vec<char> = b.to_lowercase().chars().collect();
    let (m, n) = (a_chars.len(), b_chars.len());
    if m == 0 {
        return n;
    }
    if n == 0 {
        return m;
    }
    let mut prev: Vec<usize> = (0..=n).collect();
    let mut curr = vec![0usize; n + 1];
    for i in 1..=m {
        curr[0] = i;
        for j in 1..=n {
            let cost = if a_chars[i - 1] == b_chars[j - 1] { 0 } else { 1 };
            curr[j] = (prev[j] + 1).min(curr[j - 1] + 1).min(prev[j - 1] + cost);
        }
        std::mem::swap(&mut prev, &mut curr);
    }
    prev[n]
}

fn suggest_closest<'a, I>(input: &str, candidates: I) -> Option<String>
where
    I: IntoIterator<Item = &'a str>,
{
    let mut best: Option<(usize, &str)> = None;
    let max_dist = (input.len() / 2).clamp(1, 3);
    for cand in candidates {
        let d = levenshtein(input, cand);
        if d > 0 && d <= max_dist {
            if best.map_or(true, |(bd, _)| d < bd) {
                best = Some((d, cand));
            }
        }
    }
    best.map(|(_, s)| s.to_string())
}

/// Signed shoelace area: > 0 means Counter-Clockwise (CCW), < 0 means Clockwise (CW).
fn signed_shoelace_area(polygon: &[[f64; 2]]) -> f64 {
    let n = polygon.len();
    if n < 3 {
        return 0.0;
    }
    let mut area = 0.0;
    for i in 0..n {
        let j = (i + 1) % n;
        area += polygon[i][0] * polygon[j][1];
        area -= polygon[j][0] * polygon[i][1];
    }
    area / 2.0
}

fn extract_base_axis(val: &serde_json::Value) -> Option<String> {
    let s = val.as_str()?.trim();
    if s.parse::<f64>().is_ok() {
        return Some(s.to_string());
    }
    if let Some((axis, _)) = s.split_once('+') {
        Some(axis.trim().to_string())
    } else if let Some((axis, _)) = s.split_once('-') {
        let a = axis.trim();
        if a.is_empty() {
            None
        } else {
            Some(a.to_string())
        }
    } else {
        Some(s.to_string())
    }
}

fn is_decimal_numeric(s: &str) -> bool {
    let t = s.trim();
    t.contains('.') && t.parse::<f64>().is_ok()
}

fn validate_point_ref_with_radial_name(
    point_val: &serde_json::Value,
    grids: &Grids,
    elem_tag: &str,
    field: &str,
    radial_name: Option<&str>,
    diags: &mut Vec<Diagnostic>,
) {
    // 1. Explicit radial object syntax: { r, theta, radial? }
    if let Some(obj) = point_val.as_object() {
        if let (Some(r_val), Some(t_val)) = (obj.get("r"), obj.get("theta")) {
            let resolved_rad = if let Some(name) = obj.get("radial").and_then(|v| v.as_str()).or(radial_name) {
                match grids.merged_radial_named(name) {
                    Some(g) => Some(g),
                    None => {
                        let mut avail: Vec<&str> = grids.radial_grids.keys().map(|s| s.as_str()).collect();
                        avail.sort();
                        let sug = suggest_closest(name, avail.iter().copied());
                        let hint = match &sug {
                            Some(s) => format!("Did you mean '{}'? Available radial_grids: {:?}", s, avail),
                            None => format!("Available radial_grids: {:?}", avail),
                        };
                        diags.push(
                            Diagnostic::new(
                                "E101_UNKNOWN_RADIAL_GRID",
                                DiagnosticLevel::Error,
                                Some(elem_tag.to_string()),
                                format!("{}.radial", field),
                                format!("Named radial grid '{}' is not defined.", name),
                                hint,
                            )
                            .with_suggestion(sug),
                        );
                        return;
                    }
                }
            } else {
                grids.merged_radial()
            };

            if let Some((_, axes_r, axes_theta)) = resolved_rad {
                if let Some(r_axis) = extract_base_axis(r_val) {
                    if r_axis.parse::<f64>().is_err() && !axes_r.contains_key(&r_axis) {
                        let avail = sorted_keys(&axes_r);
                        let sug = suggest_closest(&r_axis, avail.iter().map(|s| s.as_str()));
                        let hint = match &sug {
                            Some(s) => format!("Did you mean '{}'? Available radial.axes_r: {:?}", s, avail),
                            None => format!("Available radial.axes_r: {:?}", avail),
                        };
                        diags.push(
                            Diagnostic::new(
                                "E101_UNKNOWN_GRID_AXIS",
                                DiagnosticLevel::Error,
                                Some(elem_tag.to_string()),
                                format!("{}.r", field),
                                format!("Radial axis '{}' not found in radial.axes_r.", r_axis),
                                hint,
                            )
                            .with_suggestion(sug),
                        );
                    }
                }
                if let Some(t_axis) = extract_base_axis(t_val) {
                    if t_axis.parse::<f64>().is_err() && !axes_theta.contains_key(&t_axis) {
                        let avail = sorted_keys(&axes_theta);
                        let sug = suggest_closest(&t_axis, avail.iter().map(|s| s.as_str()));
                        let hint = match &sug {
                            Some(s) => format!("Did you mean '{}'? Available radial.axes_theta: {:?}", s, avail),
                            None => format!("Available radial.axes_theta: {:?}", avail),
                        };
                        diags.push(
                            Diagnostic::new(
                                "E101_UNKNOWN_GRID_AXIS",
                                DiagnosticLevel::Error,
                                Some(elem_tag.to_string()),
                                format!("{}.theta", field),
                                format!("Angle axis '{}' not found in radial.axes_theta.", t_axis),
                                hint,
                            )
                            .with_suggestion(sug),
                        );
                    }
                }
            }
            return;
        }
    }

    // 2. Tuple syntax: [GX, GY] or [GR, GT]
    if let Some(arr) = point_val.as_array() {
        if arr.len() < 2 {
            diags.push(Diagnostic::new(
                "E101_INVALID_GRID_TUPLE",
                DiagnosticLevel::Error,
                Some(elem_tag.to_string()),
                field.to_string(),
                format!("Grid coordinate tuple must have 2 items, found {}.", arr.len()),
                "Use [axis_x, axis_y] or { r: 'R1', theta: 'T1' }.",
            ));
            return;
        }

        let a0 = extract_base_axis(&arr[0]);
        let a1 = extract_base_axis(&arr[1]);

        if let Some(name) = radial_name {
            let Some((_, axes_r, axes_theta)) = grids.merged_radial_named(name) else {
                let mut avail: Vec<&str> = grids.radial_grids.keys().map(|s| s.as_str()).collect();
                avail.sort();
                let sug = suggest_closest(name, avail.iter().copied());
                let hint = match &sug {
                    Some(s) => format!("Did you mean '{}'? Available radial_grids: {:?}", s, avail),
                    None => format!("Available radial_grids: {:?}", avail),
                };
                diags.push(
                    Diagnostic::new(
                        "E101_UNKNOWN_RADIAL_GRID",
                        DiagnosticLevel::Error,
                        Some(elem_tag.to_string()),
                        "placement.radial".to_string(),
                        format!("Named radial grid '{}' is not defined.", name),
                        hint,
                    )
                    .with_suggestion(sug),
                );
                return;
            };
            if let Some(k0) = &a0 {
                if k0.parse::<f64>().is_err() && !axes_r.contains_key(k0) {
                    let avail = sorted_keys(&axes_r);
                    let sug = suggest_closest(k0, avail.iter().map(|s| s.as_str()));
                    diags.push(
                        Diagnostic::new(
                            "E101_UNKNOWN_GRID_AXIS",
                            DiagnosticLevel::Error,
                            Some(elem_tag.to_string()),
                            format!("{}[0]", field),
                            format!("Radial axis '{}' not found in radial_grids.{}.axes_r.", k0, name),
                            format!("Available axes_r: {:?}", avail),
                        )
                        .with_suggestion(sug),
                    );
                }
            }
            if let Some(k1) = &a1 {
                if k1.parse::<f64>().is_err() && !axes_theta.contains_key(k1) {
                    let avail = sorted_keys(&axes_theta);
                    let sug = suggest_closest(k1, avail.iter().map(|s| s.as_str()));
                    diags.push(
                        Diagnostic::new(
                            "E101_UNKNOWN_GRID_AXIS",
                            DiagnosticLevel::Error,
                            Some(elem_tag.to_string()),
                            format!("{}[1]", field),
                            format!("Angle axis '{}' not found in radial_grids.{}.axes_theta.", k1, name),
                            format!("Available axes_theta: {:?}", avail),
                        )
                        .with_suggestion(sug),
                    );
                }
            }
            return;
        }

        let axes_x = grids.merged_axes_x();
        let axes_y = grids.merged_axes_y();
        let merged_rad = grids.merged_radial();

        let in_cart_x = a0
            .as_ref()
            .map(|k| axes_x.contains_key(k) || is_decimal_numeric(k))
            .unwrap_or(false);
        let in_cart_y = a1
            .as_ref()
            .map(|k| axes_y.contains_key(k) || is_decimal_numeric(k))
            .unwrap_or(false);
        if in_cart_x && in_cart_y {
            return;
        }

        let in_rad_r = merged_rad
            .as_ref()
            .and_then(|(_, ar, _)| a0.as_ref().map(|k| ar.contains_key(k)))
            .unwrap_or(false);
        let in_rad_t = merged_rad
            .as_ref()
            .and_then(|(_, _, at)| a1.as_ref().map(|k| at.contains_key(k)))
            .unwrap_or(false);
        let num_0 = a0.as_ref().map(|k| k.parse::<f64>().is_ok()).unwrap_or(false);
        let num_1 = a1.as_ref().map(|k| k.parse::<f64>().is_ok()).unwrap_or(false);

        if merged_rad.is_some()
            && ((in_rad_r && in_rad_t)
                || (!(in_cart_x || in_cart_y) && ((in_rad_r && num_1) || (num_0 && in_rad_t))))
        {
            return;
        }

        let axes_r_ref = merged_rad.as_ref().map(|(_, ar, _)| ar);
        let axes_t_ref = merged_rad.as_ref().map(|(_, _, at)| at);

        if let Some(k0) = &a0 {
            if !in_cart_x && !in_rad_r {
                let mut cands: Vec<String> = sorted_keys(&axes_x);
                if let Some(ar) = axes_r_ref {
                    cands.extend(sorted_keys(ar));
                }
                let sug = suggest_closest(k0, cands.iter().map(|s| s.as_str()));
                let prefix = sug
                    .as_ref()
                    .map(|s| format!("Did you mean '{}'? ", s))
                    .unwrap_or_default();
                diags.push(
                    Diagnostic::new(
                        "E101_UNKNOWN_GRID_AXIS",
                        DiagnosticLevel::Error,
                        Some(elem_tag.to_string()),
                        format!("{}[0]", field),
                        format!("Grid axis '{}' not found in axes_x or radial.axes_r.", k0),
                        format!(
                            "{}Available axes_x: {:?}{}",
                            prefix,
                            sorted_keys(&axes_x),
                            axes_r_ref
                                .map(|ar| format!(", radial.axes_r: {:?}", sorted_keys(ar)))
                                .unwrap_or_default()
                        ),
                    )
                    .with_suggestion(sug),
                );
            }
        }
        if let Some(k1) = &a1 {
            if !in_cart_y && !in_rad_t {
                let mut cands: Vec<String> = sorted_keys(&axes_y);
                if let Some(at) = axes_t_ref {
                    cands.extend(sorted_keys(at));
                }
                let sug = suggest_closest(k1, cands.iter().map(|s| s.as_str()));
                let prefix = sug
                    .as_ref()
                    .map(|s| format!("Did you mean '{}'? ", s))
                    .unwrap_or_default();
                diags.push(
                    Diagnostic::new(
                        "E101_UNKNOWN_GRID_AXIS",
                        DiagnosticLevel::Error,
                        Some(elem_tag.to_string()),
                        format!("{}[1]", field),
                        format!("Grid axis '{}' not found in axes_y or radial.axes_theta.", k1),
                        format!(
                            "{}Available axes_y: {:?}{}",
                            prefix,
                            sorted_keys(&axes_y),
                            axes_t_ref
                                .map(|at| format!(", radial.axes_theta: {:?}", sorted_keys(at)))
                                .unwrap_or_default()
                        ),
                    )
                    .with_suggestion(sug),
                );
            }
        }
    }
}

fn validate_point_ref(
    point_val: &serde_json::Value,
    grids: &Grids,
    elem_tag: &str,
    field: &str,
    diags: &mut Vec<Diagnostic>,
) {
    validate_point_ref_with_radial_name(point_val, grids, elem_tag, field, None, diags);
}

fn check_positive_dim(
    val: Option<f64>,
    elem_tag: &str,
    field: &str,
    diags: &mut Vec<Diagnostic>,
) {
    if let Some(v) = val {
        if !v.is_finite() || v <= 0.0 {
            diags.push(Diagnostic::new(
                "E108_INVALID_DIMENSION",
                DiagnosticLevel::Error,
                Some(elem_tag.to_string()),
                field,
                format!("Dimension '{}' must be > 0, found {:.3}.", field, v),
                format!("Set '{}' to a positive finite number in meters (e.g., 0.25).", field),
            ));
        }
    }
}

/// Parses raw YAML/JSON text and runs full semantic validation, converting syntax errors into `E001_YAML_SYNTAX`.
pub fn validate_yaml_str(content: &str, strict: bool) -> ValidationReport {
    match crate::parser::parse_manifest_yaml_str(content) {
        Ok(manifest) => validate_manifest_with_options(&manifest, strict),
        Err(err) => {
            let loc = err.location();
            let line = loc.as_ref().map(|l| l.line());
            let column = loc.as_ref().map(|l| l.column());
            let loc_hint = match (line, column) {
                (Some(l), Some(c)) => format!(
                    "Check YAML indentation, colons, and field types around line {}, column {}. Run `debim schema` for syntax reference.",
                    l, c
                ),
                _ => "Check YAML syntax, indentation, and required top-level keys (`project`, `spatial_structure`, `elements`).".to_string(),
            };
            let mut d = Diagnostic::new(
                "E001_YAML_SYNTAX",
                DiagnosticLevel::Error,
                None,
                "manifest",
                format!("Failed to parse .debim YAML: {}", err),
                loc_hint,
            );
            d.line = line;
            d.column = column;
            ValidationReport {
                schema_version: crate::default_json_schema_version(),
                valid: false,
                strict,
                error_count: 1,
                warning_count: 0,
                diagnostics: vec![d],
            }
        }
    }
}

/// Performs deep semantic validation on a ProjectManifest (standard mode: warnings do not block compilation).
pub fn validate_manifest(manifest: &ProjectManifest) -> ValidationReport {
    validate_manifest_with_options(manifest, false)
}

/// Performs deep semantic validation with optional `--strict` mode (promotes all warnings to errors).
pub fn validate_manifest_with_options(manifest: &ProjectManifest, strict: bool) -> ValidationReport {
    let mut diags: Vec<Diagnostic> = Vec::new();

    // 0. Validate storeys (duplicate IDs & invalid height)
    let mut seen_storeys: HashSet<&str> = HashSet::new();
    for (s_idx, st) in manifest.spatial_structure.storeys.iter().enumerate() {
        if !seen_storeys.insert(st.id.as_str()) {
            diags.push(Diagnostic::new(
                "E111_DUPLICATE_STOREY_ID",
                DiagnosticLevel::Error,
                None,
                format!("spatial_structure.storeys[{}].id", s_idx),
                format!("Duplicate storey ID '{}'.", st.id),
                "Assign a unique ID to every storey (e.g., L1, L2, L3).",
            ));
        }
        if !st.height.is_finite() || st.height <= 0.0 {
            diags.push(Diagnostic::new(
                "E112_INVALID_STOREY_HEIGHT",
                DiagnosticLevel::Error,
                None,
                format!("spatial_structure.storeys[{}].height", s_idx),
                format!("Storey '{}' has non-positive height ({:.3}m).", st.id, st.height),
                "Set storey height to a positive value in meters (e.g., 3.2).",
            ));
        }
    }

    // 0b. Validate component references and repeat_storeys before expansion
    let declared_storeys: HashSet<&str> = manifest
        .spatial_structure
        .storeys
        .iter()
        .map(|s| s.id.as_str())
        .collect();
    for (idx, elem) in manifest.elements.iter().enumerate() {
        if let Some(comp_name) = &elem.component {
            if !manifest.components.contains_key(comp_name) {
                let mut avail: Vec<&str> = manifest.components.keys().map(|s| s.as_str()).collect();
                avail.sort();
                let sug = suggest_closest(comp_name, avail.iter().copied());
                let hint = match &sug {
                    Some(s) => format!("Did you mean '{}'? Declared components: {:?}", s, avail),
                    None => format!("Declared components: {:?}", avail),
                };
                let tag = elem
                    .tag
                    .clone()
                    .unwrap_or_else(|| format!("{}-{}", elem.class, idx + 1));
                diags.push(
                    Diagnostic::new(
                        "E107_UNKNOWN_COMPONENT",
                        DiagnosticLevel::Error,
                        Some(tag),
                        "component",
                        format!("Component '{}' is not defined in manifest.components.", comp_name),
                        hint,
                    )
                    .with_suggestion(sug),
                );
            }
        }
    }
    if !declared_storeys.is_empty() {
        for (r_idx, rule) in manifest.repeat_storeys.iter().enumerate() {
            if !declared_storeys.contains(rule.template_storey.as_str()) {
                let mut avail: Vec<&str> = declared_storeys.iter().copied().collect();
                avail.sort();
                let sug = suggest_closest(&rule.template_storey, avail.iter().copied());
                let hint = match &sug {
                    Some(s) => format!("Did you mean '{}'? Available storeys: {:?}", s, avail),
                    None => format!("Available storeys: {:?}", avail),
                };
                diags.push(
                    Diagnostic::new(
                        "E102_UNKNOWN_STOREY",
                        DiagnosticLevel::Error,
                        None,
                        format!("repeat_storeys[{}].template_storey", r_idx),
                        format!(
                            "Template storey '{}' not found in spatial_structure.storeys.",
                            rule.template_storey
                        ),
                        hint,
                    )
                    .with_suggestion(sug),
                );
            }
        }
    }

    let expanded_owned;
    let manifest = if !manifest.components.is_empty() || !manifest.repeat_storeys.is_empty() {
        expanded_owned = expand_manifest(manifest);
        &expanded_owned
    } else {
        manifest
    };

    // 1. Validate Radial Grid radii >= 0 (including sub_grids)
    if let Some((_, resolved_r, _)) = manifest.grids.merged_radial() {
        for (axis, r) in resolved_r {
            if r < 0.0 {
                diags.push(Diagnostic::new(
                    "E103_NEGATIVE_RADIUS",
                    DiagnosticLevel::Error,
                    None,
                    format!("grids.radial.axes_r.{}", axis),
                    format!("Radial axis '{}' has negative radius ({:.3}m).", axis, r),
                    "Set radius to a non-negative value (>= 0.0).",
                ));
            }
        }
    }
    for (grid_name, rg) in &manifest.grids.radial_grids {
        for (axis, r) in rg.resolved_axes_r(None) {
            if r < 0.0 {
                diags.push(Diagnostic::new(
                    "E103_NEGATIVE_RADIUS",
                    DiagnosticLevel::Error,
                    None,
                    format!("grids.radial_grids.{}.axes_r.{}", grid_name, axis),
                    format!(
                        "Radial grid '{}' axis '{}' has negative radius ({:.3}m).",
                        grid_name, axis, r
                    ),
                    "Set radius to a non-negative value (>= 0.0).",
                ));
            }
        }
    }

    // Collect known storeys, materials, and walls (for host_wall checks)
    let storey_ids: Vec<String> = manifest
        .spatial_structure
        .storeys
        .iter()
        .map(|s| s.id.clone())
        .collect();
    let storey_map: HashMap<&str, f64> = manifest
        .spatial_structure
        .storeys
        .iter()
        .map(|s| (s.id.as_str(), s.height))
        .collect();
    let storey_set: HashSet<&str> = storey_ids.iter().map(|s| s.as_str()).collect();
    let material_ids: HashSet<&str> = manifest.materials.iter().map(|m| m.id.as_str()).collect();
    let mut seen_tags: HashSet<String> = HashSet::new();
    let mut used_storeys: HashSet<String> = HashSet::new();

    // Pre-index wall geometry (tag -> (length, height)) for opening host_wall checks
    let mut wall_dims: HashMap<String, (f64, f64)> = HashMap::new();
    let mut roof_tags: HashSet<String> = HashSet::new();
    for (idx, elem) in manifest.elements.iter().enumerate() {
        let tag = elem
            .tag
            .clone()
            .unwrap_or_else(|| format!("{}-{}", elem.class, idx + 1));
        if elem.class == "IfcRoof" {
            roof_tags.insert(tag);
        } else if elem.class == "IfcWall" {
            if let Some(p) = &elem.placement {
                let len = match (&p.from_grid, &p.to_grid) {
                    (Some(fg), Some(tg)) => {
                        let p1 = resolve_point2d(fg, &manifest.grids);
                        let p2 = resolve_point2d(tg, &manifest.grids);
                        ((p2[0] - p1[0]).powi(2) + (p2[1] - p1[1]).powi(2)).sqrt()
                    }
                    _ => 0.0,
                };
                let st_h = p
                    .storey
                    .as_deref()
                    .and_then(|sid| storey_map.get(sid).copied())
                    .unwrap_or(3.0);
                let h = if elem.clip_to_roof.is_some() {
                    f64::INFINITY
                } else if let Some(tp) = &elem.top_profile {
                    if tp.len() >= 2 {
                        tp.iter().map(|pt| pt[1]).fold(0.0_f64, f64::max)
                    } else {
                        elem.height.unwrap_or(st_h)
                    }
                } else if elem.height_start.is_some() || elem.height_end.is_some() {
                    let def_h = elem.height.unwrap_or(st_h);
                    elem.height_start.unwrap_or(def_h).max(elem.height_end.unwrap_or(def_h))
                } else {
                    elem.height.unwrap_or(st_h)
                };
                wall_dims.insert(tag, (len, h));
            }
        }
    }

    // 2. Validate every element
    for (idx, elem) in manifest.elements.iter().enumerate() {
        let tag = elem
            .tag
            .clone()
            .unwrap_or_else(|| format!("{}-{}", elem.class, idx + 1));

        // Check known element class
        if !KNOWN_ELEMENT_CLASSES.contains(&elem.class.as_str()) {
            let sug = suggest_closest(&elem.class, KNOWN_ELEMENT_CLASSES.iter().copied());
            let hint = match &sug {
                Some(s) => format!(
                    "Did you mean '{}'? Supported classes include IfcColumn, IfcBeam, IfcWall, IfcCurtainWall, IfcSlab, IfcSpace, IfcRoof, IfcStair, IfcDoor, IfcWindow.",
                    s
                ),
                None => "Use a valid IFC4 class (IfcColumn, IfcBeam, IfcWall, IfcCurtainWall, IfcSlab, IfcSpace, IfcRoof, IfcStair, IfcDoor, IfcWindow).".to_string(),
            };
            diags.push(
                Diagnostic::new(
                    "E113_UNKNOWN_ELEMENT_CLASS",
                    DiagnosticLevel::Error,
                    Some(tag.clone()),
                    "class",
                    format!("Unknown element class '{}'.", elem.class),
                    hint,
                )
                .with_suggestion(sug),
            );
            continue;
        }

        if let Some(explicit_tag) = &elem.tag {
            if !seen_tags.insert(explicit_tag.clone()) {
                diags.push(Diagnostic::new(
                    "W201_DUPLICATE_TAG",
                    DiagnosticLevel::Warning,
                    Some(tag.clone()),
                    "tag",
                    format!("Duplicate element tag '{}'.", explicit_tag),
                    "Assign a unique tag per element for deterministic QTO and IFC tracking.",
                ));
            }
        }

        if !material_ids.is_empty() {
            if let Some(mat) = &elem.material {
                if !material_ids.contains(mat.as_str()) {
                    let mut avail: Vec<&str> = material_ids.iter().copied().collect();
                    avail.sort();
                    let sug = suggest_closest(mat, avail.iter().copied());
                    let hint = match &sug {
                        Some(s) => format!("Did you mean '{}'? Declared materials: {:?}", s, avail),
                        None => format!("Declared materials: {:?}", avail),
                    };
                    diags.push(
                        Diagnostic::new(
                            "W202_UNKNOWN_MATERIAL",
                            DiagnosticLevel::Warning,
                            Some(tag.clone()),
                            "material",
                            format!("Material '{}' is not declared in manifest.materials.", mat),
                            hint,
                        )
                        .with_suggestion(sug),
                    );
                }
            }
        }

        // Strict positive dimension checks
        if let Some(prof) = &elem.profile {
            check_positive_dim(prof.width, &tag, "profile.width", &mut diags);
            check_positive_dim(prof.depth, &tag, "profile.depth", &mut diags);
            check_positive_dim(prof.diameter, &tag, "profile.diameter", &mut diags);
        }
        check_positive_dim(elem.width, &tag, "width", &mut diags);
        check_positive_dim(elem.depth, &tag, "depth", &mut diags);
        check_positive_dim(elem.thickness, &tag, "thickness", &mut diags);
        check_positive_dim(elem.height, &tag, "height", &mut diags);
        check_positive_dim(elem.overall_width, &tag, "overall_width", &mut diags);
        check_positive_dim(elem.overall_height, &tag, "overall_height", &mut diags);
        for (field, val_opt) in [("height_start", elem.height_start), ("height_end", elem.height_end)] {
            if let Some(v) = val_opt {
                if !v.is_finite() || v < 0.0 {
                    diags.push(Diagnostic::new(
                        "E108_INVALID_DIMENSION",
                        DiagnosticLevel::Error,
                        Some(tag.clone()),
                        field,
                        format!("{} must be >= 0, found {:.3}.", field, v),
                        format!("Set {} to 0.0 or a positive height in meters.", field),
                    ));
                }
            }
        }
        if let Some(roof_tag) = &elem.clip_to_roof {
            if !roof_tags.contains(roof_tag.as_str()) {
                let mut avail: Vec<&str> = roof_tags.iter().map(|s| s.as_str()).collect();
                avail.sort();
                let sug = suggest_closest(roof_tag, avail.iter().copied());
                let hint = match &sug {
                    Some(s) => format!("Did you mean '{}'? Available roofs: {:?}", s, avail),
                    None => format!("Available roofs: {:?}", avail),
                };
                diags.push(
                    Diagnostic::new(
                        "E114_UNKNOWN_CLIP_ROOF",
                        DiagnosticLevel::Error,
                        Some(tag.clone()),
                        "clip_to_roof",
                        format!("Wall '{}' references unknown clip_to_roof '{}'.", tag, roof_tag),
                        hint,
                    )
                    .with_suggestion(sug),
                );
            }
        }
        if let Some(sill) = elem.sill_height {
            if !sill.is_finite() || sill < 0.0 {
                diags.push(Diagnostic::new(
                    "E108_INVALID_DIMENSION",
                    DiagnosticLevel::Error,
                    Some(tag.clone()),
                    "sill_height",
                    format!("sill_height must be >= 0, found {:.3}.", sill),
                    "Set sill_height to 0.0 or a positive height above floor level (e.g., 0.9).",
                ));
            }
        }
        if let Some(pitch) = elem.pitch_deg {
            if !pitch.is_finite() || pitch < 0.0 || pitch >= 89.0 {
                diags.push(Diagnostic::new(
                    "E108_INVALID_DIMENSION",
                    DiagnosticLevel::Error,
                    Some(tag.clone()),
                    "pitch_deg",
                    format!("Roof pitch_deg must be within [0, 89), found {:.2}°.", pitch),
                    "Set pitch_deg to a realistic roof slope in degrees (e.g., 15.0–45.0).",
                ));
            }
        }

        // Opening host_wall checks
        if matches!(elem.class.as_str(), "IfcDoor" | "IfcWindow") {
            if let Some(hw) = &elem.host_wall {
                match wall_dims.get(hw) {
                    None => {
                        let mut avail: Vec<&str> = wall_dims.keys().map(|s| s.as_str()).collect();
                        avail.sort();
                        let sug = suggest_closest(hw, avail.iter().copied());
                        let hint = match &sug {
                            Some(s) => format!("Did you mean '{}'? Available walls: {:?}", s, avail),
                            None => format!("Available walls: {:?}", avail),
                        };
                        diags.push(
                            Diagnostic::new(
                                "E109_UNKNOWN_HOST_WALL",
                                DiagnosticLevel::Error,
                                Some(tag.clone()),
                                "host_wall",
                                format!("{} '{}' references unknown host_wall '{}'.", elem.class, tag, hw),
                                hint,
                            )
                            .with_suggestion(sug),
                        );
                    }
                    Some(&(w_len, w_h)) => {
                        let op_w = elem.overall_width.or(elem.width).unwrap_or(0.9);
                        let op_h = elem.overall_height.or(elem.height).unwrap_or(2.0);
                        let sill = elem.sill_height.unwrap_or(0.0);
                        if w_len > 0.0 && op_w > w_len + 1e-4 {
                            diags.push(Diagnostic::new(
                                "E110_OPENING_EXCEEDS_WALL",
                                DiagnosticLevel::Error,
                                Some(tag.clone()),
                                "overall_width",
                                format!(
                                    "{} '{}' width ({:.2}m) exceeds host wall '{}' length ({:.2}m).",
                                    elem.class, tag, op_w, hw, w_len
                                ),
                                format!("Reduce opening width to <= {:.2}m or lengthen wall '{}'.", w_len, hw),
                            ));
                        }
                        if w_h > 0.0 && (sill + op_h) > w_h + 1e-4 {
                            diags.push(Diagnostic::new(
                                "E110_OPENING_EXCEEDS_WALL",
                                DiagnosticLevel::Error,
                                Some(tag.clone()),
                                "overall_height",
                                format!(
                                    "{} '{}' top (sill {:.2}m + height {:.2}m = {:.2}m) exceeds host wall '{}' height ({:.2}m).",
                                    elem.class, tag, sill, op_h, sill + op_h, hw, w_h
                                ),
                                format!("Reduce sill_height/overall_height so total <= {:.2}m.", w_h),
                            ));
                        }
                    }
                }
            }
        }

        let Some(placement) = &elem.placement else {
            if matches!(
                elem.class.as_str(),
                "IfcColumn" | "IfcBeam" | "IfcWall" | "IfcCurtainWall" | "IfcSlab" | "IfcSpace" | "IfcRoof"
            ) {
                diags.push(Diagnostic::new(
                    "E106_MISSING_PLACEMENT",
                    DiagnosticLevel::Error,
                    Some(tag.clone()),
                    "placement",
                    format!("Element '{}' ({}) is missing 'placement'.", tag, elem.class),
                    "Add a placement block with storey and grid/from_grid/to_grid/boundary.",
                ));
            }
            continue;
        };

        // Track referenced storeys & validate existence
        for st_opt in [&placement.storey, &placement.base_storey, &placement.top_storey] {
            if let Some(st_id) = st_opt {
                used_storeys.insert(st_id.clone());
            }
        }

        if !storey_set.is_empty() {
            for (field_name, st_opt) in [
                ("placement.storey", &placement.storey),
                ("placement.base_storey", &placement.base_storey),
                ("placement.top_storey", &placement.top_storey),
            ] {
                if let Some(st_id) = st_opt {
                    if !storey_set.contains(st_id.as_str()) {
                        let sug = suggest_closest(st_id, storey_ids.iter().map(|s| s.as_str()));
                        let hint = match &sug {
                            Some(s) => format!("Did you mean '{}'? Available storeys: {:?}", s, storey_ids),
                            None => format!("Available storeys: {:?}", storey_ids),
                        };
                        diags.push(
                            Diagnostic::new(
                                "E102_UNKNOWN_STOREY",
                                DiagnosticLevel::Error,
                                Some(tag.clone()),
                                field_name,
                                format!("Storey '{}' not found in spatial_structure.storeys.", st_id),
                                hint,
                            )
                            .with_suggestion(sug),
                        );
                    }
                }
            }
        }

        match elem.class.as_str() {
            "IfcColumn" => {
                if let Some(pos) = &placement.position {
                    if pos.len() < 2 {
                        diags.push(Diagnostic::new(
                            "E106_MISSING_PLACEMENT",
                            DiagnosticLevel::Error,
                            Some(tag.clone()),
                            "placement.position",
                            format!("IfcColumn '{}' has invalid 'placement.position' (expected [x, y] or [x, y, z]).", tag),
                            "Specify placement.position: [x, y] or [x, y, z].",
                        ));
                    }
                } else if let Some(g) = &placement.grid {
                    validate_point_ref(g, &manifest.grids, &tag, "placement.grid", &mut diags);
                } else {
                    diags.push(Diagnostic::new(
                        "E106_MISSING_PLACEMENT",
                        DiagnosticLevel::Error,
                        Some(tag.clone()),
                        "placement.grid",
                        format!("IfcColumn '{}' is missing 'placement.grid' or 'placement.position'.", tag),
                        "Specify placement.grid: ['1', 'A'] or placement.position: [x, y].",
                    ));
                }
            }
            "IfcBeam" | "IfcWall" | "IfcCurtainWall" => {
                let p1_opt: Option<[f64; 2]> = if let Some(fp) = &placement.from_pos {
                    if fp.len() >= 2 {
                        Some([fp[0], fp[1]])
                    } else {
                        diags.push(Diagnostic::new(
                            "E106_MISSING_PLACEMENT",
                            DiagnosticLevel::Error,
                            Some(tag.clone()),
                            "placement.from_pos",
                            format!("{} '{}' has invalid 'placement.from_pos'.", elem.class, tag),
                            "Specify placement.from_pos: [x, y] or [x, y, z].",
                        ));
                        None
                    }
                } else if let Some(fg) = &placement.from_grid {
                    validate_point_ref(fg, &manifest.grids, &tag, "placement.from_grid", &mut diags);
                    Some(resolve_point2d(fg, &manifest.grids))
                } else {
                    diags.push(Diagnostic::new(
                        "E106_MISSING_PLACEMENT",
                        DiagnosticLevel::Error,
                        Some(tag.clone()),
                        "placement.from_grid",
                        format!("{} '{}' is missing 'placement.from_grid' or 'placement.from_pos'.", elem.class, tag),
                        "Specify placement.from_grid/to_grid or placement.from_pos/to_pos.",
                    ));
                    None
                };

                let p2_opt: Option<[f64; 2]> = if let Some(tp) = &placement.to_pos {
                    if tp.len() >= 2 {
                        Some([tp[0], tp[1]])
                    } else {
                        diags.push(Diagnostic::new(
                            "E106_MISSING_PLACEMENT",
                            DiagnosticLevel::Error,
                            Some(tag.clone()),
                            "placement.to_pos",
                            format!("{} '{}' has invalid 'placement.to_pos'.", elem.class, tag),
                            "Specify placement.to_pos: [x, y] or [x, y, z].",
                        ));
                        None
                    }
                } else if let Some(tg) = &placement.to_grid {
                    validate_point_ref(tg, &manifest.grids, &tag, "placement.to_grid", &mut diags);
                    Some(resolve_point2d(tg, &manifest.grids))
                } else {
                    diags.push(Diagnostic::new(
                        "E106_MISSING_PLACEMENT",
                        DiagnosticLevel::Error,
                        Some(tag.clone()),
                        "placement.to_grid",
                        format!("{} '{}' is missing 'placement.to_grid' or 'placement.to_pos'.", elem.class, tag),
                        "Specify placement.from_grid/to_grid or placement.from_pos/to_pos.",
                    ));
                    None
                };

                if let Some(mg) = &placement.mid_grid {
                    validate_point_ref(mg, &manifest.grids, &tag, "placement.mid_grid", &mut diags);
                }
                if let Some(r) = placement.radius {
                    if r <= 0.0 {
                        diags.push(Diagnostic::new(
                            "E108_INVALID_DIMENSION",
                            DiagnosticLevel::Error,
                            Some(tag.clone()),
                            "placement.radius",
                            format!("{} '{}' has non-positive arc radius ({:.4}m).", elem.class, tag, r),
                            "Specify a positive arc radius in meters (radius > 0).",
                        ));
                    } else if let (Some(p1), Some(p2)) = (p1_opt, p2_opt) {
                        let chord = ((p2[0] - p1[0]).powi(2) + (p2[1] - p1[1]).powi(2)).sqrt();
                        let half_chord = 0.5 * chord;
                        if chord > 1e-4 && r < half_chord - 1e-6 {
                            diags.push(Diagnostic::new(
                                "E108_INVALID_DIMENSION",
                                DiagnosticLevel::Error,
                                Some(tag.clone()),
                                "placement.radius",
                                format!(
                                    "{} '{}' arc radius ({:.4}m) is smaller than half the chord length ({:.4}m).",
                                    elem.class, tag, r, half_chord
                                ),
                                format!("Increase placement.radius to at least {:.4}m.", half_chord),
                            ));
                        }
                    }
                }
                if let (Some(p1), Some(p2)) = (p1_opt, p2_opt) {
                    let len = ((p2[0] - p1[0]).powi(2) + (p2[1] - p1[1]).powi(2)).sqrt();
                    if len < 1e-4 {
                        diags.push(Diagnostic::new(
                            "E104_ZERO_LENGTH_ELEMENT",
                            DiagnosticLevel::Error,
                            Some(tag.clone()),
                            "placement.from_grid / to_grid",
                            format!(
                                "{} '{}' resolves to zero length (start == end at [{:.3}, {:.3}]).",
                                elem.class, tag, p1[0], p1[1]
                            ),
                            "Ensure start and end points resolve to two distinct 2D points.",
                        ));
                    }
                }
            }
            "IfcSlab" | "IfcSpace" | "IfcRoof" => {
                let pts: Vec<[f64; 2]> = if let Some(bp) = &placement.boundary_points {
                    bp.clone()
                } else if let Some(b) = &placement.boundary {
                    for (bi, pt) in b.iter().enumerate() {
                        validate_point_ref(
                            pt,
                            &manifest.grids,
                            &tag,
                            &format!("placement.boundary[{}]", bi),
                            &mut diags,
                        );
                    }
                    b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect()
                } else {
                    Vec::new()
                };

                if pts.len() < 3 {
                    diags.push(Diagnostic::new(
                        "E105_INVALID_BOUNDARY",
                        DiagnosticLevel::Error,
                        Some(tag.clone()),
                        "placement.boundary",
                        format!(
                            "{} '{}' boundary requires at least 3 points, found {}.",
                            elem.class,
                            tag,
                            pts.len()
                        ),
                        "Provide at least 3 non-collinear vertices in placement.boundary or boundary_points.",
                    ));
                } else if calc_shoelace_area(&pts) < 1e-4 {
                    diags.push(Diagnostic::new(
                        "E105_INVALID_BOUNDARY",
                        DiagnosticLevel::Error,
                        Some(tag.clone()),
                        "placement.boundary",
                        format!("{} '{}' has degenerate zero-area boundary polygon.", elem.class, tag),
                        "Check that boundary vertices are not duplicated or collinear.",
                    ));
                } else if signed_shoelace_area(&pts) < 0.0 {
                    diags.push(Diagnostic::new(
                        "W203_CW_POLYGON_WINDING",
                        DiagnosticLevel::Warning,
                        Some(tag.clone()),
                        "placement.boundary",
                        format!("{} '{}' boundary vertices are ordered Clockwise (CW) instead of Counter-Clockwise (CCW).", elem.class, tag),
                        "Reverse the vertex order in placement.boundary so the polygon winds Counter-Clockwise (+Z upward normal).",
                    ));
                }
            }
            _ => {
                if let Some(g) = &placement.grid {
                    validate_point_ref_with_radial_name(
                        g,
                        &manifest.grids,
                        &tag,
                        "placement.grid",
                        placement.radial.as_deref(),
                        &mut diags,
                    );
                }
            }
        }
    }

    // 3. Warn on declared storeys that have zero elements
    if !manifest.elements.is_empty() {
        for st in &manifest.spatial_structure.storeys {
            if !used_storeys.contains(&st.id) {
                diags.push(Diagnostic::new(
                    "W204_UNREFERENCED_STOREY",
                    DiagnosticLevel::Warning,
                    None,
                    format!("spatial_structure.storeys.{}", st.id),
                    format!("Storey '{}' has no elements placed on it.", st.id),
                    "Add elements referencing this storey or remove it if unused.",
                ));
            }
        }
    }

    // In --strict mode, promote all Warnings to Errors
    if strict {
        for d in &mut diags {
            if d.level == DiagnosticLevel::Warning {
                d.level = DiagnosticLevel::Error;
            }
        }
    }

    let error_count = diags
        .iter()
        .filter(|d| d.level == DiagnosticLevel::Error)
        .count();
    let warning_count = diags
        .iter()
        .filter(|d| d.level == DiagnosticLevel::Warning)
        .count();

    ValidationReport {
        schema_version: crate::default_json_schema_version(),
        valid: error_count == 0,
        strict,
        error_count,
        warning_count,
        diagnostics: diags,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_ai_diagnostics_catches_bad_grid_storey_and_zero_length() {
        let yaml = r#"
project:
  name: "Broken AI Draft"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.5 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 5.0 }
elements:
  - class: IfcColumn
    tag: C-BAD-GRID
    placement: { grid: ["99", "Z"], storey: L1 }
  - class: IfcColumn
    tag: C-BAD-STOREY
    placement: { grid: ["1", "A"], storey: L9 }
  - class: IfcWall
    tag: W-ZERO
    placement: { from_grid: ["1", "A"], to_grid: ["1", "A"], storey: L1 }
  - class: IfcSlab
    tag: S-BAD
    placement: { boundary: [["1", "A"], ["2", "A"]], storey: L1 }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).unwrap();
        let report = validate_manifest(&manifest);
        assert!(!report.valid);
        assert!(report.error_count >= 5);
        assert!(report.diagnostics.iter().any(|d| d.code == "E101_UNKNOWN_GRID_AXIS"));
        assert!(report.diagnostics.iter().any(|d| d.code == "E102_UNKNOWN_STOREY"));
        assert!(report.diagnostics.iter().any(|d| d.code == "E104_ZERO_LENGTH_ELEMENT"));
        assert!(report.diagnostics.iter().any(|d| d.code == "E105_INVALID_BOUNDARY"));
    }

    #[test]
    fn test_strict_diagnostics_fuzzy_hints_dimensions_openings_and_cw_winding() {
        let yaml = r#"
project: { name: "Strict Diagnostics Test" }
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.0 }
    - { id: L1, name: Duplicate, elevation: 3.0, height: -1.0 }
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: CONC_240, name: "Concrete 240" }
elements:
  - class: IfcColum
    tag: C-TYPO
    placement: { grid: ["1", "A"], storey: L1 }
  - class: IfcColumn
    tag: C-NEG
    material: CONC_24
    profile: { width: -0.3, depth: 0.3 }
    placement: { grid: ["1", "A"], storey: L1 }
  - class: IfcWall
    tag: W-MAIN
    thickness: 0.15
    height: 3.0
    placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 }
  - class: IfcDoor
    tag: D-BAD-HOST
    host_wall: W-MAI
    overall_width: 0.9
    overall_height: 2.1
    placement: { storey: L1 }
  - class: IfcWindow
    tag: WIN-TOO-BIG
    host_wall: W-MAIN
    overall_width: 5.0
    overall_height: 2.5
    sill_height: 1.0
    placement: { storey: L1 }
  - class: IfcSlab
    tag: S-CW
    thickness: 0.15
    placement:
      storey: L1
      boundary: [["1", "A"], ["1", "B"], ["2", "B"], ["2", "A"]]
"#;
        let rep = validate_yaml_str(yaml, false);
        assert!(!rep.valid);
        assert!(rep.diagnostics.iter().any(|d| d.code == "E111_DUPLICATE_STOREY_ID"));
        assert!(rep.diagnostics.iter().any(|d| d.code == "E112_INVALID_STOREY_HEIGHT"));
        assert!(rep.diagnostics.iter().any(|d| d.code == "E113_UNKNOWN_ELEMENT_CLASS" && d.suggestion.as_deref() == Some("IfcColumn")));
        assert!(rep.diagnostics.iter().any(|d| d.code == "E108_INVALID_DIMENSION"));
        assert!(rep.diagnostics.iter().any(|d| d.code == "E109_UNKNOWN_HOST_WALL" && d.suggestion.as_deref() == Some("W-MAIN")));
        assert!(rep.diagnostics.iter().any(|d| d.code == "E110_OPENING_EXCEEDS_WALL"));
        assert!(rep.diagnostics.iter().any(|d| d.code == "W202_UNKNOWN_MATERIAL" && d.suggestion.as_deref() == Some("CONC_240")));
        assert!(rep.diagnostics.iter().any(|d| d.code == "W203_CW_POLYGON_WINDING"));
        assert!(rep.warning_count >= 2);

        // In --strict mode, warnings become errors (warning_count == 0)
        let strict_rep = validate_yaml_str(yaml, true);
        assert!(strict_rep.strict);
        assert_eq!(strict_rep.warning_count, 0);
        assert_eq!(strict_rep.error_count, rep.error_count + rep.warning_count);
    }

    #[test]
    fn test_yaml_syntax_error_returns_structured_e001() {
        let broken = "project:\n  name: [unclosed\n";
        let rep = validate_yaml_str(broken, false);
        assert!(!rep.valid);
        assert_eq!(rep.error_count, 1);
        assert_eq!(rep.diagnostics[0].code, "E001_YAML_SYNTAX");
        assert!(rep.diagnostics[0].line.is_some());
    }

    #[test]
    fn test_mep_ifc4_classes_accepted() {
        let yaml = r#"
project:
  name: MEP Test
grids:
  axes_x:
    "1": 0.0
  axes_y:
    "A": 0.0
storeys:
  - id: L1
    name: Level 1
    elevation: 0.0
    height: 3.0
elements:
  - class: IfcSanitaryTerminal
    tag: WC-L1
    placement: { storey: L1, pos: [1.0, 1.0, 0.0] }
  - class: IfcPipeSegment
    tag: P-01
    placement: { storey: L1, start: [0.0, 0.0, 0.5], end: [1.0, 0.0, 0.5] }
  - class: IfcElectricDistributionBoard
    tag: DB-MAIN
    placement: { storey: L1, pos: [0.5, 0.5, 1.5] }
  - class: IfcLightFixture
    tag: LF-01
    placement: { storey: L1, pos: [2.0, 2.0, 2.8] }
  - class: IfcOutlet
    tag: OUT-01
    placement: { storey: L1, pos: [0.2, 0.0, 0.3] }
  - class: IfcSwitchingDevice
    tag: SW-01
    placement: { storey: L1, pos: [0.2, 0.5, 1.2] }
  - class: IfcUnitaryEquipment
    tag: AC-01
    placement: { storey: L1, pos: [2.5, 2.5, 2.4] }
  - class: IfcFlowMovingDevice
    tag: PUMP-01
    placement: { storey: L1, pos: [3.0, 0.0, 0.0] }
  - class: IfcDistributionChamberElement
    tag: MH-01
    placement: { storey: L1, pos: [4.0, 0.0, -0.5] }
  - class: IfcPump
    tag: PUMP-02
    placement: { storey: L1, pos: [3.5, 0.0, 0.0] }
  - class: IfcValve
    tag: VLV-01
    placement: { storey: L1, pos: [3.2, 0.0, 0.2] }
"#;
        let rep = validate_yaml_str(yaml, false);
        let e113: Vec<_> = rep
            .diagnostics
            .iter()
            .filter(|d| d.code == "E113_UNKNOWN_ELEMENT_CLASS")
            .collect();
        assert!(e113.is_empty(), "Unexpected E113 diagnostics: {:?}", e113);
    }
}
