use std::collections::{HashMap, HashSet};

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use super::geometry::{extract_geometries_parallel, ElementGeometry, MappedGeomCache};
use super::graph::IfcGraph;
use super::placement::{vec3_cross, vec3_dot, vec3_norm, vec3_normalize, Mat4, PlacementCache};
use super::step_parser::{EntityId, StepModel};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ImportOptions {
    /// If true, mark CSG boolean solids for Python fallback even when base solid can be approximated.
    #[serde(default)]
    pub strict_geometry: bool,
    /// Include IfcSpace entities in output manifest.
    #[serde(default = "default_true")]
    pub include_spaces: bool,
    /// Include MEP entities (pipes, ducts, fittings, terminals, controllers, devices).
    #[serde(default = "default_true")]
    pub include_mep: bool,
    /// Optional project name override.
    #[serde(default)]
    pub project_name: Option<String>,
}

fn default_true() -> bool {
    true
}

impl Default for ImportOptions {
    fn default() -> Self {
        Self {
            strict_geometry: false,
            include_spaces: true,
            include_mep: true,
            project_name: None,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ImportStats {
    pub schema: String,
    pub length_scale: f64,
    pub total_step_entities: usize,
    pub extracted_elements: usize,
    pub fast_path_elements: usize,
    pub fallback_elements: usize,
    pub parse_ms: f64,
    pub graph_ms: f64,
    pub geometry_ms: f64,
    pub emit_ms: f64,
    pub total_ms: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ImportResult {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub yaml: String,
    pub manifest: Value,
    pub fallback_global_ids: Vec<String>,
    pub stats: ImportStats,
}

/// Grid clustering helper matching Python `importer.py` (0.05m tolerance).
struct GridCluster {
    x_order: Vec<String>,
    x_vals: HashMap<String, f64>,
    y_order: Vec<String>,
    y_vals: HashMap<String, f64>,
}

impl GridCluster {
    fn new() -> Self {
        Self {
            x_order: Vec::new(),
            x_vals: HashMap::new(),
            y_order: Vec::new(),
            y_vals: HashMap::new(),
        }
    }

    fn get_or_create_x(&mut self, val: f64) -> String {
        let v = round2(val);
        for k in &self.x_order {
            if (self.x_vals[k] - v).abs() < 0.05 {
                return k.clone();
            }
        }
        let tag = format!("GX_{}", self.x_order.len() + 1);
        self.x_order.push(tag.clone());
        self.x_vals.insert(tag.clone(), v);
        tag
    }

    fn get_or_create_y(&mut self, val: f64) -> String {
        let v = round2(val);
        for k in &self.y_order {
            if (self.y_vals[k] - v).abs() < 0.05 {
                return k.clone();
            }
        }
        let tag = format!("GY_{}", self.y_order.len() + 1);
        self.y_order.push(tag.clone());
        self.y_vals.insert(tag.clone(), v);
        tag
    }

    fn ensure_non_empty(&mut self) {
        if self.x_order.is_empty() {
            self.x_order.push("GX_1".to_string());
            self.x_vals.insert("GX_1".to_string(), 0.0);
            self.x_order.push("GX_2".to_string());
            self.x_vals.insert("GX_2".to_string(), 6.0);
        }
        if self.y_order.is_empty() {
            self.y_order.push("GY_1".to_string());
            self.y_vals.insert("GY_1".to_string(), 6.0);
            self.y_order.push("GY_2".to_string());
            self.y_vals.insert("GY_2".to_string(), 0.0);
        }
    }

    fn to_json(&self) -> Value {
        let mut ax = serde_json::Map::new();
        for k in &self.x_order {
            ax.insert(k.clone(), json!(self.x_vals[k]));
        }
        let mut ay = serde_json::Map::new();
        for k in &self.y_order {
            ay.insert(k.clone(), json!(self.y_vals[k]));
        }
        json!({
            "axes_x": ax,
            "axes_y": ay,
        })
    }
}

struct MaterialRegistry {
    order: Vec<String>,
    items: HashMap<String, (String, String, String)>, // id -> (name, category, unit_cost_ref)
}

impl MaterialRegistry {
    fn new() -> Self {
        let mut reg = Self {
            order: Vec::new(),
            items: HashMap::new(),
        };
        reg.insert(
            "CONC_280",
            "Structural Concrete 280 ksc",
            "concrete",
            "MAT-CONC-01",
        );
        reg.insert(
            "STEEL_STRUCT",
            "Structural Steel",
            "steel",
            "MAT-STEEL-DB16",
        );
        reg
    }

    fn insert(&mut self, id: &str, name: &str, category: &str, cost_ref: &str) {
        if !self.items.contains_key(id) {
            self.order.push(id.to_string());
            self.items.insert(
                id.to_string(),
                (name.to_string(), category.to_string(), cost_ref.to_string()),
            );
        }
    }

    fn resolve(
        &mut self,
        model: &StepModel<'_>,
        graph: &IfcGraph,
        elem_id: EntityId,
        default_id: &str,
    ) -> String {
        let mat_name = graph.get_material_name(model, elem_id);
        let elem_name = model.name(elem_id);
        let raw_label = mat_name.as_deref().or(elem_name.as_deref());
        let raw_label = match raw_label {
            Some(s) if !s.trim().is_empty() => s.trim(),
            _ => return default_id.to_string(),
        };

        let clean_id: String = raw_label
            .chars()
            .map(|c| {
                if c.is_ascii_alphanumeric() || c == '_' {
                    c.to_ascii_uppercase()
                } else {
                    '_'
                }
            })
            .take(24)
            .collect();

        if clean_id.is_empty() {
            return default_id.to_string();
        }

        if !self.items.contains_key(&clean_id) {
            let combined = format!(
                "{} {}",
                mat_name.as_deref().unwrap_or(""),
                elem_name.as_deref().unwrap_or("")
            )
            .to_ascii_uppercase();

            let (cat, cost_ref) = if ["TIMBER", "WOOD", "LUMBER", "PLYWOOD"]
                .iter()
                .any(|k| combined.contains(k))
            {
                ("timber", "MAT-TIMBER-01")
            } else if ["STEEL", "METAL", "SS400", "SM490", "WIDE", "W-"]
                .iter()
                .any(|k| combined.contains(k))
                || looks_like_steel_section(&combined)
            {
                ("steel", "MAT-STEEL-STRUCT")
            } else if combined.contains("CONC") {
                ("concrete", "MAT-CONC-01")
            } else {
                ("masonry", "MAT-BRICK-01")
            };

            self.insert(&clean_id, raw_label, cat, cost_ref);
        }
        clean_id
    }

    fn category(&self, id: &str) -> &str {
        self.items
            .get(id)
            .map(|(_, c, _)| c.as_str())
            .unwrap_or("concrete")
    }

    fn to_json(&self) -> Value {
        let arr: Vec<Value> = self
            .order
            .iter()
            .map(|id| {
                let (name, cat, cost_ref) = &self.items[id];
                json!({
                    "id": id,
                    "name": name,
                    "category": cat,
                    "unit_cost_ref": cost_ref,
                })
            })
            .collect();
        Value::Array(arr)
    }
}

fn looks_like_steel_section(s: &str) -> bool {
    for token in s.split(|c: char| !c.is_ascii_alphanumeric()) {
        for prefix in &["W", "H", "2L", "UB", "UC"] {
            if let Some(rest) = token.strip_prefix(prefix) {
                if rest.starts_with(|c: char| c.is_ascii_digit()) {
                    return true;
                }
            }
        }
    }
    false
}

/// All concrete IfcElement subtypes we consider for catch-all extraction (excluding openings & virtual elements).
fn is_concrete_ifc_element(upper_type: &str) -> bool {
    if matches!(
        upper_type,
        "IFCOPENINGELEMENT"
            | "IFCOPENINGSTANDARDCASE"
            | "IFCFEATUREELEMENTSUBTRACTION"
            | "IFCFEATUREELEMENTADDITION"
            | "IFCPROJECTIONELEMENT"
            | "IFCDISTRIBUTIONPORT"
            | "IFCPORT"
            | "IFCGRID"
            | "IFCANNOTATION"
            | "IFCSPACE"
            | "IFCSITE"
            | "IFCBUILDING"
            | "IFCBUILDINGSTOREY"
            | "IFCPROJECT"
    ) {
        return false;
    }
    // Check known IFC2X3 / IFC4 / IFC4X3 concrete IfcElement subtypes
    matches!(
        upper_type,
        "IFCWALL"
            | "IFCWALLSTANDARDCASE"
            | "IFCWALLELEMENTEDCASE"
            | "IFCCURTAINWALL"
            | "IFCCOLUMN"
            | "IFCCOLUMNSTANDARDCASE"
            | "IFCBEAM"
            | "IFCBEAMSTANDARDCASE"
            | "IFCSLAB"
            | "IFCSLABSTANDARDCASE"
            | "IFCSLABELEMENTEDCASE"
            | "IFCROOF"
            | "IFCDOOR"
            | "IFCDOORSTANDARDCASE"
            | "IFCWINDOW"
            | "IFCWINDOWSTANDARDCASE"
            | "IFCCOVERING"
            | "IFCFOOTING"
            | "IFCPILE"
            | "IFCSTAIR"
            | "IFCSTAIRFLIGHT"
            | "IFCRAMP"
            | "IFCRAMPFLIGHT"
            | "IFCRAILING"
            | "IFCMEMBER"
            | "IFCMEMBERSTANDARDCASE"
            | "IFCPLATE"
            | "IFCPLATESTANDARDCASE"
            | "IFCCHIMNEY"
            | "IFCSHADINGDEVICE"
            | "IFCBUILDINGELEMENTPROXY"
            | "IFCBUILDINGELEMENTPART"
            | "IFCELEMENTASSEMBLY"
            | "IFCDISCRETEACCESSORY"
            | "IFCFASTENER"
            | "IFCMECHANICALFASTENER"
            | "IFCREINFORCINGBAR"
            | "IFCREINFORCINGMESH"
            | "IFCTENDON"
            | "IFCTENDONANCHOR"
            | "IFCFURNISHINGELEMENT"
            | "IFCFURNITURE"
            | "IFCSYSTEMFURNITUREELEMENT"
            | "IFCTRANSPORTELEMENT"
            | "IFCCIVILELEMENT"
            | "IFCGEOGRAPHICELEMENT"
            | "IFCDISTRIBUTIONELEMENT"
            | "IFCDISTRIBUTIONFLOWELEMENT"
            | "IFCDISTRIBUTIONCONTROLELEMENT"
            | "IFCDISTRIBUTIONCHAMBERELEMENT"
            | "IFCFLOWSEGMENT"
            | "IFCDUCTSEGMENT"
            | "IFCPIPESEGMENT"
            | "IFCCABLESEGMENT"
            | "IFCCABLECARRIERSEGMENT"
            | "IFCFLOWFITTING"
            | "IFCDUCTFITTING"
            | "IFCPIPEFITTING"
            | "IFCCABLEFITTING"
            | "IFCCABLECARRIERFITTING"
            | "IFCJUNCTIONBOX"
            | "IFCFLOWTERMINAL"
            | "IFCAIRTERMINAL"
            | "IFCSANITARYTERMINAL"
            | "IFCAUDIOVISUALAPPLIANCE"
            | "IFCCOMMUNICATIONSAPPLIANCE"
            | "IFCELECTRICAPPLIANCE"
            | "IFCFIRESUPPRESSIONTERMINAL"
            | "IFCLAMP"
            | "IFCLIGHTFIXTURE"
            | "IFCMEDICALDEVICE"
            | "IFCOUTLET"
            | "IFCSPACEHEATER"
            | "IFCSTACKTERMINAL"
            | "IFCWASTETERMINAL"
            | "IFCFLOWCONTROLLER"
            | "IFCVALVE"
            | "IFCDAMPER"
            | "IFCAIRTERMINALBOX"
            | "IFCELECTRICDISTRIBUTIONBOARD"
            | "IFCELECTRICTIMECONTROL"
            | "IFCFLOWMETER"
            | "IFCPROTECTIVEDEVICE"
            | "IFCSWITCHINGDEVICE"
            | "IFCFLOWMOVINGDEVICE"
            | "IFCCOMPRESSOR"
            | "IFCFAN"
            | "IFCPUMP"
            | "IFCENERGYCONVERSIONDEVICE"
            | "IFCAIRTOAIRHEATRECOVERY"
            | "IFCBOILER"
            | "IFCBURNER"
            | "IFCCHILLER"
            | "IFCCOIL"
            | "IFCCONDENSER"
            | "IFCCOOLEDBEAM"
            | "IFCCOOLINGTOWER"
            | "IFCELECTRICGENERATOR"
            | "IFCELECTRICMOTOR"
            | "IFCENGINE"
            | "IFCEVAPORATIVECOOLER"
            | "IFCEVAPORATOR"
            | "IFCHEATEXCHANGER"
            | "IFCHUMIDIFIER"
            | "IFCMOTORCONNECTION"
            | "IFCSOLARDEVICE"
            | "IFCTRANSFORMER"
            | "IFCTUBEBUNDLE"
            | "IFCUNITARYEQUIPMENT"
            | "IFCFLOWSTORAGEDEVICE"
            | "IFCELECTRICFLOWSTORAGEDEVICE"
            | "IFCTANK"
            | "IFCFLOWTREATMENTDEVICE"
            | "IFCDUCTSILENCER"
            | "IFCFILTER"
            | "IFCINTERCEPTOR"
            | "IFCACTUATOR"
            | "IFCALARM"
            | "IFCCONTROLLER"
            | "IFCFLOWINSTRUMENT"
            | "IFCPROTECTIVEDEVICETRIPPINGUNIT"
            | "IFCSENSOR"
            | "IFCUNITARYCONTROLELEMENT"
            | "IFCEQUIPMENTELEMENT"
            | "IFCPROXY"
            | "IFCVIBRATIONISOLATOR"
            | "IFCVIBRATIONDAMPER"
            | "IFCVIRTUALELEMENT"
            | "IFCTENDONCONDUIT"
            | "IFCSURFACEFEATURE"
            | "IFCSIGN"
            // IFC4.3 Infrastructure / Civil / Rail / Road / Earthworks
            | "IFCTRACKELEMENT"
            | "IFCEARTHWORKSFILL"
            | "IFCEARTHWORKSCUT"
            | "IFCEARTHWORKSELEMENT"
            | "IFCBRIDGE"
            | "IFCBRIDGEPART"
            | "IFCROAD"
            | "IFCROADPART"
            | "IFCALIGNMENT"
            | "IFCRAILWAY"
            | "IFCRAILWAYPART"
            | "IFCRETAININGWALL"
    )
}

/// Emit a complete `.debim` YAML manifest from parsed STEP model + O(1) graph.
pub fn emit_manifest(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    options: &ImportOptions,
) -> (String, Value, Vec<String>, f64, f64, usize) {
    let t_geom = super::PerfTimer::start();

    // 1. Collect all target element IDs that need placement & geometry extraction
    let mut candidate_ids: Vec<EntityId> = Vec::with_capacity(model.entity_count / 16);
    for (tname, ids) in model.iter_types() {
        if is_concrete_ifc_element(tname) || (options.include_spaces && tname == "IFCSPACE") {
            candidate_ids.extend_from_slice(ids);
        } else if !is_excluded_product_type(tname) {
            for &eid in ids {
                if is_product_with_representation(model, eid) {
                    candidate_ids.push(eid);
                }
            }
        }
    }
    candidate_ids.sort_unstable();
    candidate_ids.dedup();

    // 2. Parallel placement + direct geometry extraction via rayon
    let placements = PlacementCache::new();
    let mapped_cache = MappedGeomCache::new();
    let geoms = extract_geometries_parallel(
        model,
        &candidate_ids,
        &placements,
        &mapped_cache,
        options.strict_geometry,
    );
    let geometry_ms = t_geom.elapsed_ms();

    let t_emit = super::PerfTimer::start();

    // Project Info
    let proj_id_ent = model.ids_by_exact_type("IFCPROJECT").first().copied();
    let p_name = options
        .project_name
        .clone()
        .or_else(|| proj_id_ent.and_then(|id| model.name(id)))
        .unwrap_or_else(|| "Imported IFC Project".to_string());
    let p_id = proj_id_ent
        .and_then(|id| model.global_id(id))
        .unwrap_or_else(|| "PRJ-IMPORTED".to_string());

    // Storeys JSON
    let storeys_json: Vec<Value> = graph
        .storeys
        .iter()
        .map(|s| {
            json!({
                "id": s.id,
                "name": s.name,
                "elevation": s.elevation,
                "height": 3.5,
            })
        })
        .collect();

    let mut grids = GridCluster::new();
    let mut materials = MaterialRegistry::new();
    let mut elements: Vec<Value> = Vec::with_capacity(candidate_ids.len());
    let mut extracted_gids: HashSet<String> = HashSet::with_capacity(candidate_ids.len());
    let mut used_tags: HashSet<String> = HashSet::with_capacity(candidate_ids.len());
    let decomposed_parents: HashSet<EntityId> =
        graph.parent_aggregate.values().copied().collect();
    let mut fallback_gids: Vec<String> = Vec::new();
    let mut fallback_gid_set: HashSet<String> = HashSet::new();

    let mut unique_tag = |base_tag: String, gid: &str| -> String {
        if used_tags.insert(base_tag.clone()) {
            return base_tag;
        }
        let cand = format!("{}-{}", base_tag, short_gid(gid));
        if used_tags.insert(cand.clone()) {
            return cand;
        }
        let mut idx = 2usize;
        loop {
            let final_tag = format!("{}-{}", cand, idx);
            if used_tags.insert(final_tag.clone()) {
                return final_tag;
            }
            idx += 1;
        }
    };

    let mut record_fallback = |gid: &str, geom: Option<&ElementGeometry>| {
        if let Some(g) = geom {
            if g.needs_fallback && !gid.is_empty() && fallback_gid_set.insert(gid.to_string()) {
                fallback_gids.push(gid.to_string());
            }
        }
    };

    // 3. Build wall & roof children maps (IfcDoor & IfcWindow hosted on IfcWall* or IfcRoof ONLY — P4 rule)
    let mut wall_children: HashMap<EntityId, Vec<Value>> = HashMap::new();
    let mut roof_children: HashMap<EntityId, Vec<Value>> = HashMap::new();

    // Doors
    for door_id in model.ids_by_types(&["IFCDOOR", "IFCDOORSTANDARDCASE"]) {
        let gid = elem_gid(model, door_id);
        let host_id = match graph.fill_to_host.get(&door_id).copied() {
            Some(h) => h,
            None => continue, // Not hosted on IfcWall/IfcRoof (e.g. CurtainWall) -> catch-all handles it!
        };
        extracted_gids.insert(gid.clone());
        let tag = unique_tag(
            model
                .name(door_id)
                .unwrap_or_else(|| format!("DOOR-{}", short_gid(&gid))),
            &gid,
        );
        let (w, h) = extract_opening_dims(model, graph, door_id, 0.90, 2.00);
        let (offset, flipped) =
            compute_opening_offset_and_flip(model, graph, &geoms, door_id, host_id, w);
        let op_type = extract_door_operation_type(model, graph, door_id);

        let mut obj = json!({
            "class": "IfcDoor",
            "tag": tag,
            "dimensions": { "width": round3(w), "height": round3(h) },
            "offset_distance": round2(offset),
            "flipped": flipped,
        });
        if let Some(op) = op_type {
            obj["operation_type"] = json!(op);
        }
        if !gid.is_empty() {
            obj["global_id"] = json!(gid);
        }

        if is_roof(model, host_id) {
            roof_children.entry(host_id).or_default().push(obj);
        } else {
            wall_children.entry(host_id).or_default().push(obj);
        }
    }

    // Windows
    for win_id in model.ids_by_types(&["IFCWINDOW", "IFCWINDOWSTANDARDCASE"]) {
        let gid = elem_gid(model, win_id);
        let host_id = match graph.fill_to_host.get(&win_id).copied() {
            Some(h) => h,
            None => continue,
        };
        extracted_gids.insert(gid.clone());
        let tag = unique_tag(
            model
                .name(win_id)
                .unwrap_or_else(|| format!("WIN-{}", short_gid(&gid))),
            &gid,
        );
        let (w, h) = extract_opening_dims(model, graph, win_id, 1.20, 1.50);
        let (offset, flipped) =
            compute_opening_offset_and_flip(model, graph, &geoms, win_id, host_id, w);
        let op_type = extract_window_operation_type(model, graph, win_id);

        let mut obj = json!({
            "class": "IfcWindow",
            "tag": tag,
            "dimensions": { "width": round3(w), "height": round3(h) },
            "offset_distance": round2(offset),
            "sill_height": 0.8,
            "flipped": flipped,
        });
        if let Some(op) = op_type {
            obj["operation_type"] = json!(op);
        }
        if !gid.is_empty() {
            obj["global_id"] = json!(gid);
        }

        if is_roof(model, host_id) {
            roof_children.entry(host_id).or_default().push(obj);
        } else {
            wall_children.entry(host_id).or_default().push(obj);
        }
    }

    // 4.1 Columns
    for col_id in model.ids_by_types(&["IFCCOLUMN", "IFCCOLUMNSTANDARDCASE"]) {
        let gid = elem_gid(model, col_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&col_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(col_id)
                .unwrap_or_else(|| format!("COL-{}", short_gid(&gid))),
            &gid,
        );
        let mut w = pset_length_m(
            model,
            graph,
            col_id,
            &[
                "Dimensions",
                "PSet_Revit_Dimensions",
                "Qto_ColumnBaseQuantities",
                "BaseQuantities",
            ],
            &["Width", "OverallWidth"],
        )
        .unwrap_or(0.3);
        let mut d = pset_length_m(
            model,
            graph,
            col_id,
            &[
                "Dimensions",
                "PSet_Revit_Dimensions",
                "Qto_ColumnBaseQuantities",
                "BaseQuantities",
            ],
            &["Depth", "OverallDepth"],
        )
        .unwrap_or(0.3);

        let is_circle = geom
            .and_then(|g| g.extruded.as_ref())
            .map(|e| e.is_circle)
            .unwrap_or(false);

        if (w - 0.3).abs() < 1e-6 && (d - 0.3).abs() < 1e-6 {
            if let Some(ext) = geom.and_then(|g| g.extruded.as_ref()) {
                if let (Some(xd), Some(yd)) = (ext.x_dim, ext.y_dim) {
                    if xd > 0.01 && yd > 0.01 {
                        w = xd;
                        d = yd;
                    }
                }
            }
        }

        let tr = geom.map(|g| g.placement.translation()).unwrap_or([0.0, 0.0, 0.0]);
        let gx = grids.get_or_create_x(tr[0]);
        let gy = grids.get_or_create_y(tr[1]);
        let st_info = graph.storey_info(col_id);
        let st_id = st_info.id.clone();
        let mat_id = materials.resolve(model, graph, col_id, "CONC_280");

        let mut col_h = pset_length_m_large(
            model,
            graph,
            col_id,
            &[
                "Dimensions",
                "PSet_Revit_Dimensions",
                "Qto_ColumnBaseQuantities",
                "BaseQuantities",
            ],
            &["Length", "Height"],
        );
        if col_h.is_none() {
            if let Some(ext) = geom.and_then(|g| g.extruded.as_ref()) {
                if ext.depth > 0.05 && ext.ext_dir_in_elem[2].abs() > 0.7 {
                    col_h = Some(ext.depth);
                }
            }
        }
        if col_h.is_none() {
            if let Some(lb) = geom.and_then(|g| g.local_bbox) {
                let lz = lb.extents()[2];
                if lz > 0.05 {
                    col_h = Some(lz);
                }
            }
        }

        let profile_json = if is_circle {
            json!({ "shape": "CIRCULAR", "diameter": round3(w.max(d)) })
        } else {
            json!({ "shape": "BOX", "width": round3(w), "depth": round3(d) })
        };
        let mut obj = json!({
            "class": "IfcColumn",
            "tag": tag,
            "material": mat_id,
            "profile": profile_json,
            "placement": {
                "grid": [gx, gy],
                "base_storey": st_id,
                "top_storey": st_id,
            }
        });
        if let Some(h_val) = col_h {
            if (h_val - 3.5).abs() > 1e-3 {
                obj["height"] = json!(round3(h_val));
            }
        }
        if materials.category(&mat_id) == "concrete" {
            obj["reinforcement"] = json!({
                "main": "4-DB16",
                "stirrups": "RB6 @ 0.15m",
            });
        }
        push_with_gid(&mut elements, obj, &gid);
    }

    // 4.2 Beams
    for beam_id in model.ids_by_types(&["IFCBEAM", "IFCBEAMSTANDARDCASE"]) {
        let gid = elem_gid(model, beam_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&beam_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(beam_id)
                .unwrap_or_else(|| format!("BEAM-{}", short_gid(&gid))),
            &gid,
        );

        let mut length = pset_length_m_large(
            model,
            graph,
            beam_id,
            &[
                "Dimensions",
                "PSet_Revit_Dimensions",
                "Qto_BeamBaseQuantities",
                "BaseQuantities",
            ],
            &["Length"],
        )
        .unwrap_or(4.0);
        let mut w = pset_length_m(
            model,
            graph,
            beam_id,
            &[
                "PSet_Revit_Type_Dimensions",
                "PSet_Revit_Type_Construction",
                "Pset_BeamCommon",
                "Dimensions",
                "PSet_Revit_Dimensions",
                "Qto_BeamBaseQuantities",
                "BaseQuantities",
            ],
            &["bf", "FlangeWidth", "Width", "OverallWidth"],
        )
        .unwrap_or(0.2);
        let mut d = pset_length_m(
            model,
            graph,
            beam_id,
            &[
                "PSet_Revit_Type_Dimensions",
                "PSet_Revit_Type_Construction",
                "Pset_BeamCommon",
                "Dimensions",
                "PSet_Revit_Dimensions",
                "Qto_BeamBaseQuantities",
                "BaseQuantities",
            ],
            &["d", "OverallDepth", "Depth"],
        )
        .unwrap_or(0.4);

        let has_pset_w = (w - 0.2).abs() >= 1e-6;
        let has_pset_d = (d - 0.4).abs() >= 1e-6;

        let mut got_ext_dims = false;
        if let Some(ext) = geom.and_then(|g| g.extruded.as_ref()) {
            if ext.depth > 0.0 {
                length = ext.depth;
            }
            if ext.is_rect_profile {
                if let (Some(xd), Some(yd)) = (ext.x_dim, ext.y_dim) {
                    if xd > 0.0 {
                        w = xd;
                    }
                    if yd > 0.0 {
                        d = yd;
                    }
                    got_ext_dims = xd > 0.0 && yd > 0.0;
                }
            }
        }
        if !got_ext_dims {
            if let Some(lb) = geom.and_then(|g| g.local_bbox) {
                let lb_ext = lb.extents();
                let mut axes = [lb_ext[0], lb_ext[1], lb_ext[2]];
                axes.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
                if axes[2] > 0.05 {
                    if !has_pset_w && axes[0] > 0.005 {
                        w = axes[0];
                    }
                    if !has_pset_d && axes[1] > 0.005 {
                        d = axes[1];
                    }
                }
            }
        }

        let mat = geom.map(|g| g.placement).unwrap_or_else(Mat4::identity);
        let st_info = graph.storey_info(beam_id);
        let st_id = st_info.id.clone();
        let st_elev = st_info.elevation;

        let mut use_pos = false;
        let mut start_w = [0.0f64; 3];
        let mut end_w = [0.0f64; 3];

        if geom.and_then(|g| g.extruded.as_ref()).is_none() {
            if let Some(lb) = geom.and_then(|g| g.local_bbox) {
                let ext = lb.extents();
                let mut axes = [(0usize, ext[0]), (1usize, ext[1]), (2usize, ext[2])];
                axes.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
                let long_axis = axes[2].0;
                if axes[2].1 > 0.05 {
                    if !has_pset_w && axes[0].1 > 0.005 {
                        w = axes[0].1;
                    }
                    if !has_pset_d && axes[1].1 > 0.005 {
                        d = axes[1].1;
                    }
                    let c = lb.center();
                    let mut ls = c;
                    let mut le = c;
                    ls[long_axis] = lb.min[long_axis];
                    le[long_axis] = lb.max[long_axis];
                    start_w = mat.transform_point(ls);
                    end_w = mat.transform_point(le);
                    use_pos = true;
                }
            }
        }

        if !use_pos {
            let tr = mat.translation();
            let mut dir3 = [mat.x_axis()[0], mat.x_axis()[1], mat.x_axis()[2]];
            if let Some(ext) = geom.and_then(|g| g.extruded.as_ref()) {
                let wd = mat.transform_vec(ext.ext_dir_in_elem);
                let n3 = (wd[0] * wd[0] + wd[1] * wd[1] + wd[2] * wd[2]).sqrt();
                if n3 > 1e-4 {
                    dir3 = [wd[0] / n3, wd[1] / n3, wd[2] / n3];
                }
            } else {
                let n3 = (dir3[0] * dir3[0] + dir3[1] * dir3[1] + dir3[2] * dir3[2]).sqrt();
                if n3 > 1e-4 {
                    dir3 = [dir3[0] / n3, dir3[1] / n3, dir3[2] / n3];
                } else {
                    dir3 = [1.0, 0.0, 0.0];
                }
            }
            start_w = tr;
            end_w = [
                tr[0] + dir3[0] * length,
                tr[1] + dir3[1] * length,
                tr[2] + dir3[2] * length,
            ];
            if (end_w[2] - start_w[2]).abs() > 1e-3 {
                use_pos = true;
            }
        }

        let placement_json = if use_pos {
            json!({
                "from_pos": [round3(start_w[0]), round3(start_w[1]), round3(start_w[2] - st_elev)],
                "to_pos": [round3(end_w[0]), round3(end_w[1]), round3(end_w[2] - st_elev)],
                "storey": st_id,
            })
        } else {
            let gx1 = grids.get_or_create_x(start_w[0]);
            let gy1 = grids.get_or_create_y(start_w[1]);
            let mut gx2 = grids.get_or_create_x(end_w[0]);
            let gy2 = grids.get_or_create_y(end_w[1]);
            if gx1 == gx2 && gy1 == gy2 {
                gx2 = grids.get_or_create_x(end_w[0] + 0.1);
            }
            json!({
                "from_grid": [gx1, gy1],
                "to_grid": [gx2, gy2],
                "storey": st_id,
            })
        };

        let mat_id = materials.resolve(model, graph, beam_id, "CONC_280");

        let mut obj = json!({
            "class": "IfcBeam",
            "tag": tag,
            "material": mat_id,
            "profile": { "shape": "BOX", "width": round3(w), "depth": round3(d) },
            "placement": placement_json
        });
        if materials.category(&mat_id) == "concrete" {
            obj["reinforcement"] = json!({
                "main_top": "2-DB16",
                "main_bottom": "2-DB16",
                "stirrups": "RB6 @ 0.15m",
            });
        }
        push_with_gid(&mut elements, obj, &gid);
    }

    // 4.3 Walls (IfcWall, IfcWallStandardCase, IfcWallElementedCase)
    for wall_id in model.ids_by_types(&["IFCWALL", "IFCWALLSTANDARDCASE", "IFCWALLELEMENTEDCASE"]) {
        let gid = elem_gid(model, wall_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&wall_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(wall_id)
                .unwrap_or_else(|| format!("WALL-{}", short_gid(&gid))),
            &gid,
        );
        let mut length = pset_length_m_large(
            model,
            graph,
            wall_id,
            &[
                "PSet_Revit_Dimensions",
                "Dimensions",
                "Qto_WallBaseQuantities",
                "BaseQuantities",
            ],
            &["Length"],
        )
        .unwrap_or(3.0);
        let mut th = pset_length_m(
            model,
            graph,
            wall_id,
            &[
                "PSet_Revit_Dimensions",
                "Dimensions",
                "PSet_Revit_Type_Construction",
                "Qto_WallBaseQuantities",
                "BaseQuantities",
            ],
            &["Width"],
        )
        .unwrap_or(0.15);
        let mut h = pset_height_m(
            model,
            graph,
            wall_id,
            &[
                "PSet_Revit_Constraints",
                "PSet_Revit_Dimensions",
                "Dimensions",
                "Qto_WallBaseQuantities",
                "BaseQuantities",
            ],
            &["Unconnected Height", "Height"],
        )
        .unwrap_or(2.8);

        let mut offset_local_x = 0.0;
        let mut has_solid_rect = false;
        let mut has_ext_depth = false;
        if let Some(ext) = geom.and_then(|g| g.extruded.as_ref()) {
            if ext.depth > 0.0 {
                h = ext.depth;
                has_ext_depth = true;
            }
            if ext.is_rect_profile {
                if let (Some(xd), Some(yd)) = (ext.x_dim, ext.y_dim) {
                    length = xd;
                    th = yd;
                    has_solid_rect = true;
                    offset_local_x = ext.profile_offset_x;
                }
            }
        }
        if !has_solid_rect {
            if let Some(lb) = geom.and_then(|g| g.local_bbox) {
                let ext = lb.extents();
                if ext[0] > 0.05 {
                    length = ext[0];
                    offset_local_x = lb.center()[0];
                    has_solid_rect = true;
                }
                if ext[1] > 0.005 {
                    th = ext[1];
                }
                if !has_ext_depth && ext[2] > 0.05 {
                    h = ext[2];
                }
            }
        }

        let mat = geom.map(|g| g.placement).unwrap_or_else(Mat4::identity);
        let tr = mat.translation();
        let raw_dx = mat.x_axis()[0];
        let raw_dy = mat.x_axis()[1];
        let norm = raw_dx.hypot(raw_dy);
        let (dx, dy) = if norm > 1e-6 {
            (raw_dx / norm, raw_dy / norm)
        } else {
            (1.0, 0.0)
        };

        let (sx, sy, ex, ey) = if has_solid_rect {
            let start_l = offset_local_x - length * 0.5;
            let end_l = offset_local_x + length * 0.5;
            (
                tr[0] + dx * start_l,
                tr[1] + dy * start_l,
                tr[0] + dx * end_l,
                tr[1] + dy * end_l,
            )
        } else {
            (tr[0], tr[1], tr[0] + dx * length, tr[1] + dy * length)
        };

        let gx1 = grids.get_or_create_x(sx);
        let gy1 = grids.get_or_create_y(sy);
        let mut gx2 = grids.get_or_create_x(ex);
        let gy2 = grids.get_or_create_y(ey);
        if gx1 == gx2 && gy1 == gy2 {
            gx2 = grids.get_or_create_x(ex + 0.1);
        }

        let st_id = graph.storey_info(wall_id).id.clone();
        let mat_id = materials.resolve(model, graph, wall_id, "CONC_280");
        let children = wall_children.remove(&wall_id).unwrap_or_default();

        let mut wall_obj = json!({
            "class": "IfcWall",
            "tag": tag,
            "material": mat_id,
            "thickness": round3(th),
            "height": round3(h),
            "placement": {
                "from_grid": [gx1, gy1],
                "to_grid": [gx2, gy2],
                "storey": st_id,
            },
            "children": children,
        });
        if let Some(tp) = geom.and_then(|g| g.wall_top_profile.as_ref()) {
            let rounded_tp: Vec<[f64; 2]> = tp.iter().map(|p| [round3(p[0]), round3(p[1])]).collect();
            wall_obj["top_profile"] = json!(rounded_tp);
        }
        push_with_gid(&mut elements, wall_obj, &gid);
    }

    // 4.4 Slabs
    for (idx, slab_id) in model
        .ids_by_types(&["IFCSLAB", "IFCSLABSTANDARDCASE", "IFCSLABELEMENTEDCASE"])
        .into_iter()
        .enumerate()
    {
        let gid = elem_gid(model, slab_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&slab_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(slab_id)
                .unwrap_or_else(|| format!("SLAB-{}", short_gid(&gid))),
            &gid,
        );
        let pset_th = pset_length_m(
            model,
            graph,
            slab_id,
            &[
                "PSet_Revit_Dimensions",
                "Dimensions",
                "PSet_Revit_Type_Construction",
                "Qto_SlabBaseQuantities",
                "BaseQuantities",
            ],
            &["Thickness", "Default Thickness", "Depth", "Width"],
        );
        let mut th = pset_th.unwrap_or(0.15);

        let st_info = graph.storey_info(slab_id);
        let st_id = st_info.id.clone();
        let st_elev = st_info.elevation;
        let mut offset_z = 0.0;

        if let Some(ext) = geom.and_then(|g| g.extruded.as_ref()) {
            if ext.depth > 0.005 {
                th = ext.depth;
            }
        } else if pset_th.is_none() {
            if let Some(lb) = geom.and_then(|g| g.local_bbox) {
                let lz = lb.extents()[2];
                if lz > 0.005 {
                    th = lz;
                }
            }
        }
        if let Some(wb) = geom.and_then(|g| g.world_bbox) {
            offset_z = wb.max[2] - st_elev;
        }

        let placement_json = if let Some(poly) = geom.and_then(|g| g.footprint_xy.as_ref()).filter(|p| p.len() >= 3) {
            let pts: Vec<[String; 2]> = poly
                .iter()
                .map(|p| [grids.get_or_create_x(p[0]), grids.get_or_create_y(p[1])])
                .collect();
            json!({
                "boundary": pts,
                "storey": st_id,
                "offset_z": round3(offset_z),
            })
        } else if let Some(wb) = geom.and_then(|g| g.world_bbox) {
            if th <= 0.005 && (wb.max[2] - wb.min[2]) > 0.005 {
                th = wb.max[2] - wb.min[2];
            }
            let gx1 = grids.get_or_create_x(wb.min[0]);
            let gy1 = grids.get_or_create_y(wb.min[1]);
            let gx2 = grids.get_or_create_x(wb.max[0]);
            let gy2 = grids.get_or_create_y(wb.max[1]);
            json!({
                "boundary": [[gx1, gy1], [gx2, gy1], [gx2, gy2], [gx1, gy2]],
                "storey": st_id,
                "offset_z": round3(offset_z),
            })
        } else {
            let area = graph
                .get_pset_value(
                    model,
                    slab_id,
                    &["PSet_Revit_Dimensions", "Dimensions"],
                    "Area",
                )
                .and_then(|v| v.as_f64())
                .unwrap_or(16.0);
            let side = area.max(1.0).sqrt();
            let tr = geom
                .map(|g| g.placement.translation())
                .unwrap_or([(idx as f64) * 5.0, 0.0, 0.0]);
            let gx1 = grids.get_or_create_x(tr[0]);
            let gy1 = grids.get_or_create_y(tr[1]);
            let gx2 = grids.get_or_create_x(tr[0] + side);
            let gy2 = grids.get_or_create_y(tr[1] + side);
            json!({
                "boundary": [[gx1, gy1], [gx2, gy1], [gx2, gy2], [gx1, gy2]],
                "storey": st_id,
                "offset_z": round3(offset_z),
            })
        };

        let mat_id = materials.resolve(model, graph, slab_id, "CONC_280");
        push_with_gid(
            &mut elements,
            json!({
                "class": "IfcSlab",
                "tag": tag,
                "material": mat_id,
                "thickness": round3(th),
                "placement": placement_json
            }),
            &gid,
        );
    }

    // 4.5 Footings
    for (idx, ft_id) in model.ids_by_exact_type("IFCFOOTING").iter().copied().enumerate() {
        let gid = elem_gid(model, ft_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&ft_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(ft_id)
                .unwrap_or_else(|| format!("F2-{:02}", idx + 1)),
            &gid,
        );
        let st_info = graph.storey_info(ft_id);
        let (placement, dims) = build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation);
        push_with_gid(
            &mut elements,
            json!({
                "class": "IfcCustomElement",
                "tag": tag,
                "name": tag,
                "source": format_ifc_source("IfcFooting", &tag, &gid),
                "placement": placement,
                "dimensions": dims,
                "layer": "structure/footings",
            }),
            &gid,
        );
    }

    // 4.6 Roofs
    for roof_id in model.ids_by_exact_type("IFCROOF").iter().copied() {
        let gid = elem_gid(model, roof_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&roof_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(roof_id)
                .unwrap_or_else(|| format!("ROOF-{}", short_gid(&gid))),
            &gid,
        );
        let st_id = graph.storey_info(roof_id).id.clone();

        let mut pitch = graph
            .get_pset_value(model, roof_id, &["PSet_Revit_Type_Construction"], "Pitch")
            .and_then(|v| v.as_f64())
            .unwrap_or(0.0);

        if pitch == 0.0 && !tag.contains("Flat Roof") {
            if let Some(wb) = geom.and_then(|g| g.world_bbox) {
                let dz = wb.max[2] - wb.min[2];
                let span = (wb.max[0] - wb.min[0]).min(wb.max[1] - wb.min[1]);
                if dz > 0.05 && span > 0.1 {
                    pitch = ((dz / (span * 0.5)).atan().to_degrees() * 10.0).round() / 10.0;
                }
            }
        }
        let roof_type = if pitch == 0.0 { "FLAT" } else { "HIP" };

        let boundary = if let Some(wb) = geom.and_then(|g| g.world_bbox) {
            let gx1 = grids.get_or_create_x(wb.min[0]);
            let gy1 = grids.get_or_create_y(wb.min[1]);
            let gx2 = grids.get_or_create_x(wb.max[0]);
            let gy2 = grids.get_or_create_y(wb.max[1]);
            json!([[gx1, gy1], [gx2, gy1], [gx2, gy2], [gx1, gy2]])
        } else {
            grids.ensure_non_empty();
            let gx1 = grids.x_order.first().unwrap().clone();
            let gx2 = grids.x_order.last().unwrap().clone();
            let gy1 = grids.y_order.first().unwrap().clone();
            let gy2 = grids.y_order.last().unwrap().clone();
            json!([[gx1, gy1], [gx2, gy1], [gx2, gy2], [gx1, gy2]])
        };

        let mat_id = materials.resolve(model, graph, roof_id, "CONC_280");
        let children = roof_children.remove(&roof_id).unwrap_or_default();

        push_with_gid(
            &mut elements,
            json!({
                "class": "IfcRoof",
                "tag": tag,
                "material": mat_id,
                "roof_type": roof_type,
                "placement": {
                    "boundary": boundary,
                    "storey": st_id,
                    "overhang": 0.0,
                },
                "covering": { "pitch": pitch },
                "children": children,
            }),
            &gid,
        );
    }

    // 4.6.1 Spaces
    if options.include_spaces {
        for sp_id in model.ids_by_exact_type("IFCSPACE").iter().copied() {
            let gid = elem_gid(model, sp_id);
            if !extracted_gids.insert(gid.clone()) {
                continue;
            }
            let geom = geoms.get(&sp_id);
            record_fallback(&gid, geom);

            let tag = unique_tag(
                model
                    .name(sp_id)
                    .unwrap_or_else(|| format!("SPACE-{}", short_gid(&gid))),
                &gid,
            );
            let long_name = model
                .get_arg(sp_id, 7)
                .and_then(|v| v.as_str().map(|s| s.to_string()))
                .filter(|s| !s.is_empty());
            let st_id = graph.storey_info(sp_id).id.clone();

            let mut space_h = 2.80;
            if let Some(wb) = geom.and_then(|g| g.world_bbox) {
                let dz = wb.max[2] - wb.min[2];
                if dz > 0.1 {
                    space_h = round2(dz);
                }
            }
            let valid_poly = geom
                .and_then(|g| g.footprint_xy.as_ref())
                .filter(|p| {
                    if p.len() < 3 {
                        return false;
                    }
                    if let Some(wb) = geom.and_then(|g| g.world_bbox) {
                        let wb_area =
                            (wb.max[0] - wb.min[0]).max(0.0) * (wb.max[1] - wb.min[1]).max(0.0);
                        if wb_area > 1e-4 && poly_area_2d(p) < 0.25 * wb_area {
                            return false;
                        }
                    }
                    true
                });
            let space_placement = if let Some(poly) = valid_poly {
                let pts: Vec<[f64; 2]> = poly.iter().map(|p| [round4(p[0]), round4(p[1])]).collect();
                json!({
                    "boundary_points": pts,
                    "storey": st_id,
                })
            } else if let Some(wb) = geom.and_then(|g| g.world_bbox) {
                let gx1 = grids.get_or_create_x(wb.min[0]);
                let gy1 = grids.get_or_create_y(wb.min[1]);
                let gx2 = grids.get_or_create_x(wb.max[0]);
                let gy2 = grids.get_or_create_y(wb.max[1]);
                json!({
                    "boundary": [[gx1, gy1], [gx2, gy1], [gx2, gy2], [gx1, gy2]],
                    "storey": st_id,
                })
            } else {
                grids.ensure_non_empty();
                let gx1 = grids.x_order.first().unwrap().clone();
                let gx2 = grids.x_order.last().unwrap().clone();
                let gy1 = grids.y_order.first().unwrap().clone();
                let gy2 = grids.y_order.last().unwrap().clone();
                json!({
                    "boundary": [[gx1, gy1], [gx2, gy1], [gx2, gy2], [gx1, gy2]],
                    "storey": st_id,
                })
            };

            let mut obj = json!({
                "class": "IfcSpace",
                "tag": tag,
                "name": tag,
                "height": space_h,
                "placement": space_placement,
                "properties": {},
            });
            if let Some(ln) = long_name {
                obj["long_name"] = json!(ln);
            }
            push_with_gid(&mut elements, obj, &gid);
        }
    }

    // 4.7 Coverings
    for cov_id in model.ids_by_exact_type("IFCCOVERING").iter().copied() {
        let gid = elem_gid(model, cov_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&cov_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(cov_id)
                .unwrap_or_else(|| format!("COV-{}", short_gid(&gid))),
            &gid,
        );
        let st_info = graph.storey_info(cov_id);
        let st_id = st_info.id.clone();
        let st_elev = st_info.elevation;

        let area = graph
            .get_pset_value(
                model,
                cov_id,
                &[
                    "PSet_Revit_Dimensions",
                    "Dimensions",
                    "Qto_CoveringBaseQuantities",
                ],
                "Area",
            )
            .and_then(|v| v.as_f64())
            .unwrap_or(10.0);

        let mut th = pset_length_m(
            model,
            graph,
            cov_id,
            &[
                "PSet_Revit_Dimensions",
                "Dimensions",
                "PSet_Revit_Type_Construction",
                "Qto_CoveringBaseQuantities",
            ],
            &["Thickness"],
        )
        .unwrap_or(0.0);
        if th <= 0.0 {
            th = 0.02;
        }

        let raw_pred = model
            .get_arg(cov_id, 8)
            .and_then(|v| v.as_enum().map(|s| s.to_ascii_uppercase()))
            .unwrap_or_else(|| "CEILING".to_string());
        let pred_type = match raw_pred.as_str() {
            "CEILING" | "FLOORING" | "SKIRTING" | "CLADDING" | "ROOFING" | "INSULATION"
            | "MEMBRANE" => raw_pred,
            _ => "CEILING".to_string(),
        };

        let mat_z = geom.map(|g| g.placement.translation()[2]).unwrap_or(0.0);
        let mut world_z = mat_z;
        let mut boundary_opt: Option<Value> = None;
        if let Some(wb) = geom.and_then(|g| g.world_bbox) {
            world_z = wb.min[2];
            if (wb.max[0] - wb.min[0]).abs() > 0.05 && (wb.max[1] - wb.min[1]).abs() > 0.05 {
                let gx1 = grids.get_or_create_x(wb.min[0]);
                let gy1 = grids.get_or_create_y(wb.min[1]);
                let gx2 = grids.get_or_create_x(wb.max[0]);
                let gy2 = grids.get_or_create_y(wb.max[1]);
                if gx1 != gx2 && gy1 != gy2 {
                    boundary_opt = Some(json!([[gx1, gy1], [gx2, gy1], [gx2, gy2], [gx1, gy2]]));
                }
            }
        }

        let offset_z = round3(world_z - st_elev);
        let mat_id = materials.resolve(model, graph, cov_id, "CONC_280");
        let mut pl = json!({
            "storey": st_id,
            "offset_z": offset_z,
            "area": round3(area),
        });
        if let Some(b) = boundary_opt {
            pl["boundary"] = b;
        }

        push_with_gid(
            &mut elements,
            json!({
                "class": "IfcCovering",
                "tag": tag,
                "covering_type": pred_type,
                "material": mat_id,
                "thickness": round3(th),
                "placement": pl,
            }),
            &gid,
        );
    }

    // 4.8 Stairs & StairFlights
    for (cls, prefix, layer) in &[
        ("IFCSTAIR", "STAIR", "circulation/stairs"),
        ("IFCSTAIRFLIGHT", "FLIGHT", "circulation/stairflights"),
    ] {
        for eid in model.ids_by_exact_type(cls).iter().copied() {
            let gid = elem_gid(model, eid);
            if !extracted_gids.insert(gid.clone()) {
                continue;
            }
            let geom = geoms.get(&eid);
            record_fallback(&gid, geom);
            let tag = unique_tag(
                model
                    .name(eid)
                    .unwrap_or_else(|| format!("{}-{}", prefix, short_gid(&gid))),
                &gid,
            );
            let st_info = graph.storey_info(eid);
            let (placement, dims) =
                build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation);
            let pascal = pascal_ifc_name(model.get(eid).map(|e| e.type_name).unwrap_or(cls));
            push_with_gid(
                &mut elements,
                json!({
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": tag,
                    "source": format_ifc_source(&pascal, &tag, &gid),
                    "placement": placement,
                    "dimensions": dims,
                    "layer": layer,
                }),
                &gid,
            );
        }
    }

    // 4.10 Railings
    for rail_id in model.ids_by_exact_type("IFCRAILING").iter().copied() {
        let gid = elem_gid(model, rail_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&rail_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(rail_id)
                .unwrap_or_else(|| format!("RAILING-{}", short_gid(&gid))),
            &gid,
        );
        let st_info = graph.storey_info(rail_id);
        let st_id = st_info.id.clone();
        let st_elev = st_info.elevation;

        let h = pset_length_m(
            model,
            graph,
            rail_id,
            &["Pset_RailingCommon", "PSet_Revit_Type_Construction"],
            &["Height", "Railing Height"],
        )
        .unwrap_or(1.0);

        let pred_raw = model
            .get_arg(rail_id, 8)
            .and_then(|v| v.as_enum().map(|s| s.to_ascii_uppercase()));
        let pred_type = match pred_raw.as_deref() {
            Some(p) if p != "NOTDEFINED" && !p.is_empty() => p.to_string(),
            _ if tag.to_ascii_uppercase().contains("GUARD") => "GUARDRAIL".to_string(),
            _ => "HANDRAIL".to_string(),
        };

        let (p1_x, p1_y, p1_z, p2_x, p2_y, p2_z) =
            if let Some(wb) = geom.and_then(|g| g.world_bbox) {
                let mid_x = (wb.min[0] + wb.max[0]) * 0.5;
                (
                    mid_x,
                    wb.min[1],
                    wb.min[2] - st_elev,
                    mid_x,
                    wb.max[1],
                    wb.max[2] - h - st_elev,
                )
            } else {
                (0.0, 0.0, 0.0, 0.0, 3.0, 0.0)
            };

        let gx1 = grids.get_or_create_x(p1_x);
        let gy1 = grids.get_or_create_y(p1_y);
        let gx2 = grids.get_or_create_x(p2_x);
        let gy2 = grids.get_or_create_y(p2_y);

        push_with_gid(
            &mut elements,
            json!({
                "class": "IfcRailing",
                "tag": tag,
                "predefined_type": pred_type,
                "height": round3(h),
                "post_spacing": 1.5,
                "placement": {
                    "storey": st_id,
                    "from_grid": [gx1, gy1],
                    "to_grid": [gx2, gy2],
                    "from_offset": [0.0, 0.0, round3(p1_z)],
                    "to_offset": [0.0, 0.0, round3(p2_z)],
                },
                "layer": "architecture/railings",
            }),
            &gid,
        );
    }

    // 4.11 Members
    for mem_id in model.ids_by_types(&["IFCMEMBER", "IFCMEMBERSTANDARDCASE"]) {
        let gid = elem_gid(model, mem_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&mem_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(mem_id)
                .unwrap_or_else(|| format!("MEMBER-{}", short_gid(&gid))),
            &gid,
        );
        let st_info = graph.storey_info(mem_id);
        let (placement, dims) = if tag.to_ascii_lowercase().contains("stair") {
            build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation)
        } else {
            build_member_placement_and_dims(geom, &st_info.id, st_info.elevation)
        };
        let pascal = pascal_ifc_name(model.get(mem_id).map(|e| e.type_name).unwrap_or("IFCMEMBER"));
        push_with_gid(
            &mut elements,
            json!({
                "class": "IfcCustomElement",
                "tag": tag,
                "name": tag,
                "source": format_ifc_source(&pascal, &tag, &gid),
                "placement": placement,
                "dimensions": dims,
                "layer": "structure/members",
            }),
            &gid,
        );
    }

    // 4.12 Furnishing Elements & Furniture
    for furn_id in model.ids_by_types(&[
        "IFCFURNISHINGELEMENT",
        "IFCFURNITURE",
        "IFCSYSTEMFURNITUREELEMENT",
    ]) {
        let gid = elem_gid(model, furn_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&furn_id);
        record_fallback(&gid, geom);

        let tag = unique_tag(
            model
                .name(furn_id)
                .unwrap_or_else(|| format!("FURN-{}", short_gid(&gid))),
            &gid,
        );
        let st_info = graph.storey_info(furn_id);
        let (placement, dims) =
            build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation);

        let tname = model
            .get(furn_id)
            .map(|e| e.type_name.to_ascii_uppercase())
            .unwrap_or_default();

        if tname == "IFCFURNITURE" {
            push_with_gid(
                &mut elements,
                json!({
                    "class": "IfcFurniture",
                    "tag": tag,
                    "name": tag,
                    "dimensions": dims,
                    "placement": placement,
                    "layer": "interior/furniture",
                }),
                &gid,
            );
        } else if tname == "IFCFURNISHINGELEMENT" {
            push_with_gid(
                &mut elements,
                json!({
                    "class": "IfcFurnishingElement",
                    "tag": tag,
                    "name": tag,
                    "dimensions": dims,
                    "placement": placement,
                    "layer": "interior/furniture",
                }),
                &gid,
            );
        } else {
            let pascal = pascal_ifc_name(&tname);
            push_with_gid(
                &mut elements,
                json!({
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": tag,
                    "source": format_ifc_source(&pascal, &tag, &gid),
                    "placement": placement,
                    "dimensions": dims,
                    "layer": "interior/furniture",
                }),
                &gid,
            );
        }
    }

    // 4.13 - 4.18 MEP Elements (when include_mep = true)
    if options.include_mep {
        // Flow Segments
        for seg_cls in &["IFCDUCTSEGMENT", "IFCPIPESEGMENT", "IFCFLOWSEGMENT"] {
            for seg_id in model.ids_by_exact_type(seg_cls).iter().copied() {
                let gid = elem_gid(model, seg_id);
                if !extracted_gids.insert(gid.clone()) {
                    continue;
                }
                let geom = geoms.get(&seg_id);
                record_fallback(&gid, geom);

                let tag = unique_tag(
                    model
                        .name(seg_id)
                        .unwrap_or_else(|| format!("SEG-{}", short_gid(&gid))),
                    &gid,
                );
                let st_info = graph.storey_info(seg_id);
                let layer = if *seg_cls == "IFCPIPESEGMENT" {
                    "mep/pipes"
                } else {
                    "mep/ducts"
                };
                let (placement, dims) =
                    build_mep_spatial_placement_and_dims(geom, &st_info.id, st_info.elevation);
                let pascal = pascal_ifc_name(seg_cls);
                push_with_gid(
                    &mut elements,
                    json!({
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": format_ifc_source(&pascal, &tag, &gid),
                        "placement": placement,
                        "dimensions": dims,
                        "layer": layer,
                    }),
                    &gid,
                );
            }
        }

        // Flow Controllers, Valves, Dampers, Distribution Control Elements
        for fc_id in model.ids_by_exact_type("IFCFLOWCONTROLLER").iter().copied() {
            let gid = elem_gid(model, fc_id);
            if !extracted_gids.insert(gid.clone()) {
                continue;
            }
            let geom = geoms.get(&fc_id);
            record_fallback(&gid, geom);
            let tag = unique_tag(
                model
                    .name(fc_id)
                    .unwrap_or_else(|| format!("FLOW_CTRL-{}", short_gid(&gid))),
                &gid,
            );
            let st_info = graph.storey_info(fc_id);
            let (placement, dims) =
                build_custom_placement_and_dims_default(geom, &st_info.id, st_info.elevation, [0.8, 0.5, 0.4]);
            push_with_gid(
                &mut elements,
                json!({
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": tag,
                    "source": format_ifc_source("IfcFlowController", &tag, &gid),
                    "placement": placement,
                    "dimensions": dims,
                    "layer": "mep/flow_controllers",
                }),
                &gid,
            );
        }

        for (cls, layer, prefix) in &[
            ("IFCVALVE", "mep/valves", "VALVE"),
            ("IFCDAMPER", "mep/dampers", "DAMPER"),
            ("IFCDISTRIBUTIONCONTROLELEMENT", "mep/controls", "CTRL_ELEM"),
        ] {
            for eid in model.ids_by_exact_type(cls).iter().copied() {
                let gid = elem_gid(model, eid);
                if !extracted_gids.insert(gid.clone()) {
                    continue;
                }
                let geom = geoms.get(&eid);
                record_fallback(&gid, geom);
                let tag = unique_tag(
                    model
                        .name(eid)
                        .unwrap_or_else(|| format!("{}-{}", prefix, short_gid(&gid))),
                    &gid,
                );
                let st_info = graph.storey_info(eid);
                let (placement, dims) =
                    build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation);
                let pascal = pascal_ifc_name(cls);
                push_with_gid(
                    &mut elements,
                    json!({
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": format_ifc_source(&pascal, &tag, &gid),
                        "placement": placement,
                        "dimensions": dims,
                        "layer": layer,
                    }),
                    &gid,
                );
            }
        }

        // Terminals
        for term_cls in &["IFCAIRTERMINAL", "IFCSANITARYTERMINAL", "IFCFLOWTERMINAL"] {
            for term_id in model.ids_by_exact_type(term_cls).iter().copied() {
                let gid = elem_gid(model, term_id);
                if !extracted_gids.insert(gid.clone()) {
                    continue;
                }
                let geom = geoms.get(&term_id);
                record_fallback(&gid, geom);
                let tag = unique_tag(
                    model
                        .name(term_id)
                        .filter(|s| !s.trim().is_empty())
                        .unwrap_or_else(|| {
                            if *term_cls == "IFCSANITARYTERMINAL" {
                                format!("SAN-{}", term_id)
                            } else {
                                format!("TERM-{}", short_gid(&gid))
                            }
                        }),
                    &gid,
                );
                let st_info = graph.storey_info(term_id);
                let (placement, dims) = if *term_cls == "IFCSANITARYTERMINAL" {
                    build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation)
                } else {
                    build_mep_spatial_placement_and_dims(geom, &st_info.id, st_info.elevation)
                };
                let pascal = pascal_ifc_name(term_cls);
                push_with_gid(
                    &mut elements,
                    json!({
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": format_ifc_source(&pascal, &tag, &gid),
                        "placement": placement,
                        "dimensions": dims,
                        "layer": "mep/terminals",
                    }),
                    &gid,
                );
            }
        }

        // Fittings (with port-aligned junction computation!)
        for fit_cls in &["IFCFLOWFITTING", "IFCPIPEFITTING", "IFCDUCTFITTING"] {
            for fit_id in model.ids_by_exact_type(fit_cls).iter().copied() {
                let gid = elem_gid(model, fit_id);
                if !extracted_gids.insert(gid.clone()) {
                    continue;
                }
                let geom = geoms.get(&fit_id);
                record_fallback(&gid, geom);
                let tag = unique_tag(
                    model
                        .name(fit_id)
                        .unwrap_or_else(|| format!("FIT-{}", short_gid(&gid))),
                    &gid,
                );
                let st_info = graph.storey_info(fit_id);
                let (placement, dims) = build_fitting_placement_and_dims(
                    model,
                    graph,
                    &placements,
                    fit_id,
                    geom,
                    &st_info.id,
                    st_info.elevation,
                );
                let pascal = pascal_ifc_name(fit_cls);
                push_with_gid(
                    &mut elements,
                    json!({
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": format_ifc_source(&pascal, &tag, &gid),
                        "placement": placement,
                        "dimensions": dims,
                        "layer": "mep/fittings",
                    }),
                    &gid,
                );
            }
        }

        // Energy Conversion Devices
        for ecd_id in model
            .ids_by_exact_type("IFCENERGYCONVERSIONDEVICE")
            .iter()
            .copied()
        {
            let gid = elem_gid(model, ecd_id);
            if !extracted_gids.insert(gid.clone()) {
                continue;
            }
            let geom = geoms.get(&ecd_id);
            record_fallback(&gid, geom);
            let tag = unique_tag(
                model
                    .name(ecd_id)
                    .unwrap_or_else(|| format!("ECD-{}", short_gid(&gid))),
                &gid,
            );
            let st_info = graph.storey_info(ecd_id);
            let (placement, dims) =
                build_mep_spatial_placement_and_dims(geom, &st_info.id, st_info.elevation);
            push_with_gid(
                &mut elements,
                json!({
                    "class": "IfcEnergyConversionDevice",
                    "tag": tag,
                    "name": tag,
                    "dimensions": dims,
                    "placement": placement,
                    "layer": "mep/energy_conversion",
                }),
                &gid,
            );
        }

        // Flow Moving Devices
        for fmd_id in model
            .ids_by_exact_type("IFCFLOWMOVINGDEVICE")
            .iter()
            .copied()
        {
            let gid = elem_gid(model, fmd_id);
            if !extracted_gids.insert(gid.clone()) {
                continue;
            }
            let geom = geoms.get(&fmd_id);
            record_fallback(&gid, geom);
            let tag = unique_tag(
                model
                    .name(fmd_id)
                    .unwrap_or_else(|| format!("FMD-{}", short_gid(&gid))),
                &gid,
            );
            let st_info = graph.storey_info(fmd_id);
            let (placement, dims) =
                build_mep_spatial_placement_and_dims(geom, &st_info.id, st_info.elevation);
            push_with_gid(
                &mut elements,
                json!({
                    "class": "IfcFlowMovingDevice",
                    "tag": tag,
                    "name": tag,
                    "dimensions": dims,
                    "placement": placement,
                    "layer": "mep/flow_moving",
                }),
                &gid,
            );
        }
    }

    // Chimneys (architectural element; always extracted regardless of include_mep)
    for chim_id in model.ids_by_exact_type("IFCCHIMNEY").iter().copied() {
        let gid = elem_gid(model, chim_id);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        let geom = geoms.get(&chim_id);
        record_fallback(&gid, geom);
        let tag = unique_tag(
            model
                .name(chim_id)
                .filter(|s| !s.trim().is_empty())
                .unwrap_or_else(|| format!("CHIMNEY-{}", short_gid(&gid))),
            &gid,
        );
        let st_info = graph.storey_info(chim_id);
        let (placement, dims) =
            build_mep_spatial_placement_and_dims(geom, &st_info.id, st_info.elevation);
        push_with_gid(
            &mut elements,
            json!({
                "class": "IfcChimney",
                "tag": tag,
                "name": tag,
                "dimensions": dims,
                "placement": placement,
                "layer": "architecture/chimneys",
            }),
            &gid,
        );
    }

    // 4.19 Proxies, Accessories, Plates, Parts
    for (cls, layer, prefix) in &[
        ("IFCBUILDINGELEMENTPROXY", "architecture/proxies", "PROXY"),
        ("IFCDISCRETEACCESSORY", "structure/accessories", "ACC"),
        ("IFCPLATE", "structure/plates", "PLATE"),
        ("IFCPLATESTANDARDCASE", "structure/plates", "PLATE"),
        ("IFCBUILDINGELEMENTPART", "structure/parts", "PART"),
    ] {
        for eid in model.ids_by_exact_type(cls).iter().copied() {
            let gid = elem_gid(model, eid);
            if !extracted_gids.insert(gid.clone()) {
                continue;
            }
            let geom = geoms.get(&eid);
            record_fallback(&gid, geom);
            let tag = unique_tag(
                model
                    .name(eid)
                    .unwrap_or_else(|| format!("{}-{}", prefix, short_gid(&gid))),
                &gid,
            );
            let st_info = graph.storey_info(eid);
            let (placement, dims) =
                build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation);
            let pascal = pascal_ifc_name(cls);
            push_with_gid(
                &mut elements,
                json!({
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": tag,
                    "source": format_ifc_source(&pascal, &tag, &gid),
                    "placement": placement,
                    "dimensions": dims,
                    "layer": layer,
                }),
                &gid,
            );
        }
    }

    // 4.20 Generic Catch-All for ALL remaining concrete IfcElement entities
    // (including CurtainWall-hosted Doors/Windows, CurtainWalls, Beams/Pipes subtypes, etc.)
    for &eid in &candidate_ids {
        let ent = match model.get(eid) {
            Some(e) => e,
            None => continue,
        };
        let tname = ent.type_name.to_ascii_uppercase();
        if tname == "IFCSPACE" {
            continue;
        }
        if !options.include_mep && is_mep_type(&tname) {
            continue;
        }
        let gid = elem_gid(model, eid);
        if !extracted_gids.insert(gid.clone()) {
            continue;
        }
        if matches!(tname.as_str(), "IFCCURTAINWALL" | "IFCELEMENTASSEMBLY")
            && !has_own_geometry(model, eid)
            && decomposed_parents.contains(&eid)
        {
            continue;
        }
        let geom = geoms.get(&eid);
        record_fallback(&gid, geom);

        let pascal = pascal_ifc_name(&tname);
        let prefix = tname.strip_prefix("IFC").unwrap_or(&tname);
        let tag = unique_tag(
            model
                .name(eid)
                .filter(|s| !s.trim().is_empty())
                .unwrap_or_else(|| format!("{}-{}", prefix, short_gid(&gid))),
            &gid,
        );
        let st_info = graph.storey_info(eid);
        let (placement, dims) = if let Some((arc_len, radius)) =
            geom.and_then(|g| g.swept_disk).filter(|&(l, r)| l > 0.0 && r > 0.0)
        {
            let (pl, _) = build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation);
            let side = ((radius * std::f64::consts::PI.sqrt()) * 1e6).round() / 1e6;
            (
                pl,
                json!({
                    "width": round3(arc_len),
                    "depth": side,
                    "height": side,
                }),
            )
        } else {
            build_custom_placement_and_dims(geom, &st_info.id, st_info.elevation)
        };
        push_with_gid(
            &mut elements,
            json!({
                "class": "IfcCustomElement",
                "tag": tag,
                "name": tag,
                "source": format_ifc_source(&pascal, &tag, &gid),
                "placement": placement,
                "dimensions": dims,
                "layer": format!("elements/{}", pascal),
            }),
            &gid,
        );
    }

    grids.ensure_non_empty();

    let extracted_count = elements.len();
    let manifest_json = json!({
        "schema": "IFC4-Minimal",
        "project": {
            "id": p_id,
            "name": p_name,
            "units": {
                "length": "METER",
                "area": "SQUARE_METER",
                "volume": "CUBIC_METER",
            },
        },
        "spatial_structure": {
            "storeys": storeys_json,
        },
        "grids": grids.to_json(),
        "materials": materials.to_json(),
        "elements": elements,
    });

    let yaml = serde_yaml::to_string(&manifest_json).unwrap_or_default();
    let emit_ms = t_emit.elapsed_ms();

    (yaml, manifest_json, fallback_gids, geometry_ms, emit_ms, extracted_count)
}

fn has_own_geometry(model: &StepModel<'_>, eid: EntityId) -> bool {
    let rep_id = match model.get_arg(eid, 6).and_then(|v| v.as_ref()) {
        Some(id) => id,
        None => return false,
    };
    model
        .get_arg(rep_id, 2)
        .and_then(|v| v.as_list().map(|l| !l.is_empty()))
        .unwrap_or(false)
}

fn is_excluded_product_type(upper_type: &str) -> bool {
    matches!(
        upper_type,
        "IFCOPENINGELEMENT"
            | "IFCOPENINGSTANDARDCASE"
            | "IFCPROJECT"
            | "IFCSITE"
            | "IFCBUILDING"
            | "IFCBUILDINGSTOREY"
            | "IFCSPACE"
            | "IFCANNOTATION"
            | "IFCGRID"
            | "IFCPORT"
            | "IFCDISTRIBUTIONPORT"
    )
}

fn is_product_with_representation(model: &StepModel<'_>, eid: EntityId) -> bool {
    if model.global_id(eid).is_none() {
        return false;
    }
    let rep_id = match model.get_arg(eid, 6).and_then(|v| v.as_ref()) {
        Some(id) => id,
        None => return false,
    };
    let is_pds = model
        .get(rep_id)
        .map(|e| {
            e.type_name.eq_ignore_ascii_case("IFCPRODUCTDEFINITIONSHAPE")
                || e.type_name.eq_ignore_ascii_case("IFCPRODUCTREPRESENTATION")
        })
        .unwrap_or(false);
    if !is_pds {
        return false;
    }
    model
        .get_arg(rep_id, 2)
        .and_then(|v| v.as_list().map(|l| !l.is_empty()))
        .unwrap_or(false)
}

fn is_mep_type(upper: &str) -> bool {
    upper.contains("FLOW")
        || upper.contains("DUCT")
        || upper.contains("PIPE")
        || upper.contains("CABLE")
        || upper.contains("VALVE")
        || upper.contains("DAMPER")
        || upper.contains("TERMINAL")
        || upper.contains("DISTRIBUTION")
        || upper.contains("ENERGYCONVERSION")
        || upper.contains("PUMP")
        || upper.contains("FAN")
        || upper.contains("BOILER")
        || upper.contains("CHILLER")
        || upper.contains("SENSOR")
        || upper.contains("ALARM")
        || upper.contains("ACTUATOR")
}

fn elem_gid(model: &StepModel<'_>, id: EntityId) -> String {
    model
        .global_id(id)
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| format!("E{}", id))
}

fn short_gid(gid: &str) -> &str {
    let end = gid.char_indices().nth(8).map(|(i, _)| i).unwrap_or(gid.len());
    &gid[..end]
}

fn format_ifc_source(pascal: &str, tag: &str, gid: &str) -> String {
    if gid.is_empty() {
        format!("ifc/{}/{}", pascal, tag)
    } else {
        format!("ifc/{}/{}#{}", pascal, tag, gid)
    }
}

fn push_with_gid(elements: &mut Vec<Value>, mut obj: Value, gid: &str) {
    if !gid.is_empty() {
        obj["global_id"] = json!(gid);
    }
    elements.push(obj);
}

fn is_roof(model: &StepModel<'_>, id: EntityId) -> bool {
    model
        .get(id)
        .map(|e| e.type_name.eq_ignore_ascii_case("IFCROOF"))
        .unwrap_or(false)
}

fn extract_opening_dims(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    id: EntityId,
    default_w: f64,
    default_h: f64,
) -> (f64, f64) {
    let scale = model.length_scale;
    // IfcDoor / IfcWindow: OverallHeight is attr 8, OverallWidth is attr 9
    let mut h = model
        .get_arg(id, 8)
        .and_then(|v| v.as_f64())
        .map(|raw| normalize_opening_dim(raw, scale))
        .or_else(|| {
            pset_length_m(
                model,
                graph,
                id,
                &["PSet_Revit_Dimensions", "Dimensions"],
                &["Height"],
            )
        })
        .unwrap_or(default_h);
    let mut w = model
        .get_arg(id, 9)
        .and_then(|v| v.as_f64())
        .map(|raw| normalize_opening_dim(raw, scale))
        .or_else(|| {
            pset_length_m(
                model,
                graph,
                id,
                &["PSet_Revit_Dimensions", "Dimensions"],
                &["Width"],
            )
        })
        .unwrap_or(default_w);
    if w <= 0.0 {
        w = default_w;
    }
    if h <= 0.0 {
        h = default_h;
    }
    (w, h)
}

fn normalize_opening_dim(raw: f64, scale: f64) -> f64 {
    // Handle synthetic IFC files where header says MILLI (0.001) but user wrote meters directly (e.g. 1.0, 2.1)
    if scale < 0.01 && raw > 0.0 && raw < 10.0 {
        return raw;
    }
    let val_m = raw * scale;
    if (scale - 1.0).abs() < 1e-9 && val_m > 10.0 {
        val_m / 1000.0
    } else {
        val_m
    }
}

fn compute_opening_offset_and_flip(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    geoms: &HashMap<EntityId, ElementGeometry>,
    open_id: EntityId,
    host_id: EntityId,
    opening_w: f64,
) -> (f64, bool) {
    let d_mat = match geoms.get(&open_id) {
        Some(g) => g.placement,
        None => return (1.0, false),
    };
    let w_geom = match geoms.get(&host_id) {
        Some(g) => g,
        None => return (1.0, false),
    };
    let w_mat = w_geom.placement;

    // Host wall length & direction vector
    let mut w_len = pset_length_m_large(
        model,
        graph,
        host_id,
        &[
            "PSet_Revit_Dimensions",
            "Dimensions",
            "Qto_WallBaseQuantities",
            "PSet_WallCommon",
        ],
        &["Length"],
    )
    .unwrap_or(0.0);

    let vec_d = if let Some((p_s, p_e)) = w_geom.axis_local {
        let ws = w_mat.transform_point(p_s);
        let we = w_mat.transform_point(p_e);
        let vd = [we[0] - ws[0], we[1] - ws[1], we[2] - ws[2]];
        let calc_len = vec3_norm(vd);
        if w_len <= 0.0 && calc_len > 0.0 {
            w_len = calc_len;
        }
        vd
    } else {
        if w_len <= 0.0 {
            w_len = w_geom
                .extruded
                .as_ref()
                .and_then(|e| e.x_dim)
                .unwrap_or(3.0);
        }
        let xa = w_mat.x_axis();
        [xa[0] * w_len, xa[1] * w_len, xa[2] * w_len]
    };

    let d_tr = d_mat.translation();
    let w_tr = w_mat.translation();
    let w_x = w_mat.x_axis();
    let mut offset = (d_tr[0] - w_tr[0]) * w_x[0] + (d_tr[1] - w_tr[1]) * w_x[1];

    // Guard synthetic IFC files where header says MILLI (0.001) but coordinates were authored in meters
    let scale = model.length_scale;
    if scale < 0.01 && w_len > 0.0 && w_len < 0.05 {
        w_len /= scale;
        offset /= scale;
    }

    let dot_prod = vec3_dot(vec_d, w_x);
    let mut is_reversed = false;
    if dot_prod < -1e-5 {
        is_reversed = true;
        offset = w_len - offset - opening_w;
        if offset < 0.0 {
            offset = offset.abs();
        }
    } else if offset < 0.0 {
        offset = offset.abs();
    }

    let rel_mat = w_mat.invert_rigid().mul(&d_mat);
    let placement_flipped = rel_mat.0[0][0] < -0.5 || rel_mat.0[1][1] < -0.5;
    let flipped = is_reversed ^ placement_flipped;

    (offset, flipped)
}

fn extract_door_operation_type(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    door_id: EntityId,
) -> Option<String> {
    // IFC4 IfcDoor.OperationType is attr 11
    if let Some(op) = model
        .get_arg(door_id, 11)
        .and_then(|v| v.as_enum().map(|s| s.to_string()))
    {
        if !op.is_empty() && !op.eq_ignore_ascii_case("NOTDEFINED") {
            return Some(op);
        }
    }
    if let Some(op) = graph
        .get_pset_value(
            model,
            door_id,
            &["PSet_DoorCommon", "DoorCommon"],
            "OperationType",
        )
        .and_then(|v| v.as_str().map(|s| s.to_string()))
    {
        return Some(op);
    }
    // Check IfcDoorStyle / IfcDoorType attr 8 (OperationType)
    if let Some(&type_id) = graph.elem_to_type.get(&door_id) {
        if let Some(op) = model
            .get_arg(type_id, 8)
            .and_then(|v| v.as_enum().map(|s| s.to_string()))
        {
            if !op.is_empty() && !op.eq_ignore_ascii_case("NOTDEFINED") {
                return Some(op);
            }
        }
    }
    None
}

fn extract_window_operation_type(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    win_id: EntityId,
) -> Option<String> {
    // IFC4 IfcWindow.PartitioningType is attr 11
    if let Some(op) = model
        .get_arg(win_id, 11)
        .and_then(|v| v.as_enum().map(|s| s.to_string()))
    {
        if !op.is_empty() && !op.eq_ignore_ascii_case("NOTDEFINED") {
            return Some(op);
        }
    }
    if let Some(op) = graph
        .get_pset_value(
            model,
            win_id,
            &["PSet_WindowCommon", "WindowCommon"],
            "PartitioningType",
        )
        .and_then(|v| v.as_str().map(|s| s.to_string()))
    {
        return Some(op);
    }
    None
}

fn pset_length_m(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    elem_id: EntityId,
    psets: &[&str],
    props: &[&str],
) -> Option<f64> {
    for prop in props {
        if let Some(v) = graph
            .get_pset_value(model, elem_id, psets, prop)
            .and_then(|val| val.as_f64())
        {
            if v > 0.0 {
                return Some(if v > 10.0 { v / 1000.0 } else { v });
            }
        }
    }
    None
}

fn pset_length_m_large(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    elem_id: EntityId,
    psets: &[&str],
    props: &[&str],
) -> Option<f64> {
    for prop in props {
        if let Some(v) = graph
            .get_pset_value(model, elem_id, psets, prop)
            .and_then(|val| val.as_f64())
        {
            if v > 0.0 {
                return Some(if v > 100.0 { v / 1000.0 } else { v });
            }
        }
    }
    None
}

fn pset_height_m(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    elem_id: EntityId,
    psets: &[&str],
    props: &[&str],
) -> Option<f64> {
    for prop in props {
        if let Some(v) = graph
            .get_pset_value(model, elem_id, psets, prop)
            .and_then(|val| val.as_f64())
        {
            if v > 0.0 {
                return Some(if v > 50.0 { v / 1000.0 } else { v });
            }
        }
    }
    None
}

fn build_custom_placement_and_dims(
    geom: Option<&ElementGeometry>,
    st_id: &str,
    st_elev: f64,
) -> (Value, Value) {
    build_custom_placement_and_dims_default(geom, st_id, st_elev, [0.2, 0.2, 0.2])
}

fn build_custom_placement_and_dims_default(
    geom: Option<&ElementGeometry>,
    st_id: &str,
    st_elev: f64,
    default_dims: [f64; 3],
) -> (Value, Value) {
    if let Some(g) = geom {
        let rot = g.placement.euler_angles();
        if let Some(lb) = g.local_bbox {
            let ext = lb.extents();
            let w = round3(ext[0]);
            let d = round3(ext[1]);
            let h = round3(ext[2]);
            if w > 0.0 && d > 0.0 && h > 0.0 {
                let c_world = g.placement.transform_point(lb.center());
                let pos = [
                    round3(c_world[0]),
                    round3(c_world[1]),
                    round3(c_world[2] - h * 0.5 - st_elev),
                ];
                return (
                    json!({
                        "position": pos,
                        "storey": st_id,
                        "rotation": [rot.0, rot.1, rot.2],
                    }),
                    json!({ "width": w, "depth": d, "height": h }),
                );
            }
        }
        // Fallback to parametric IfcExtrudedAreaSolid dimensions (handles in-plane extrusions like vertical plates)
        if let Some(ext) = &g.extruded {
            if let (Some(xd), Some(yd)) = (ext.x_dim, ext.y_dim) {
                let dir = vec3_normalize(ext.ext_dir_in_elem).unwrap_or([0.0, 0.0, 1.0]);
                let (w_raw, d_raw, h_raw) = if dir[2].abs() > 0.9 {
                    (xd, yd, ext.depth)
                } else if dir[0].abs() > 0.9 {
                    (ext.depth, xd, yd)
                } else if dir[1].abs() > 0.9 {
                    (xd, ext.depth, yd)
                } else {
                    (xd, yd, ext.depth)
                };
                let w = round3(w_raw);
                let d = round3(d_raw);
                let h = round3(h_raw);
                if w > 0.0 && d > 0.0 && h > 0.0 {
                    let tr = g.placement.translation();
                    let pos = [round3(tr[0]), round3(tr[1]), round3(tr[2] - st_elev)];
                    return (
                        json!({
                            "position": pos,
                            "storey": st_id,
                            "rotation": [rot.0, rot.1, rot.2],
                        }),
                        json!({ "width": w, "depth": d, "height": h }),
                    );
                }
            }
        }
        let tr = g.placement.translation();
        let pos = [round3(tr[0]), round3(tr[1]), round3(tr[2] - st_elev)];
        return (
            json!({
                "position": pos,
                "storey": st_id,
                "rotation": [rot.0, rot.1, rot.2],
            }),
            json!({
                "width": default_dims[0],
                "depth": default_dims[1],
                "height": default_dims[2],
            }),
        );
    }
    (
        json!({
            "position": [0.0, 0.0, round3(-st_elev)],
            "storey": st_id,
        }),
        json!({
            "width": default_dims[0],
            "depth": default_dims[1],
            "height": default_dims[2],
        }),
    )
}

fn poly_area_2d(pts: &[[f64; 2]]) -> f64 {
    if pts.len() < 3 {
        return 0.0;
    }
    let mut sum = 0.0;
    for i in 0..pts.len() {
        let j = (i + 1) % pts.len();
        sum += pts[i][0] * pts[j][1] - pts[j][0] * pts[i][1];
    }
    (sum * 0.5).abs()
}

/// Extract diagonal pitch & true length for slanted `IfcMember` braces (matches Python `extract_member_placement_and_dims`).
fn build_member_placement_and_dims(
    geom: Option<&ElementGeometry>,
    st_id: &str,
    st_elev: f64,
) -> (Value, Value) {
    if let Some(g) = geom {
        if let Some(ext) = &g.extruded {
            let world_dir = g.placement.transform_vec(ext.ext_dir_in_elem);
            if let Some(axis) = vec3_normalize(world_dir) {
                let horiz = axis[0].hypot(axis[1]);
                if ext.depth > 1e-4 && axis[2].abs() > 1e-4 && horiz > 1e-3 {
                    let dir_up = if axis[2] < 0.0 {
                        [-axis[0], -axis[1], -axis[2]]
                    } else {
                        axis
                    };
                    let phi = dir_up[2].clamp(-1.0, 1.0).asin();
                    let psi = dir_up[1].atan2(dir_up[0]);
                    let (c_phi, s_phi) = (phi.cos(), phi.sin());
                    let (c_psi, s_psi) = (psi.cos(), psi.sin());
                    // R = Rz(psi) * Ry(-phi) matching importer.py
                    let ry = Mat4([
                        [c_phi, 0.0, -s_phi, 0.0],
                        [0.0, 1.0, 0.0, 0.0],
                        [s_phi, 0.0, c_phi, 0.0],
                        [0.0, 0.0, 0.0, 1.0],
                    ]);
                    let rz = Mat4([
                        [c_psi, -s_psi, 0.0, 0.0],
                        [s_psi, c_psi, 0.0, 0.0],
                        [0.0, 0.0, 1.0, 0.0],
                        [0.0, 0.0, 0.0, 1.0],
                    ]);
                    let rot = rz.mul(&ry).euler_angles();

                    let w = round3(ext.depth);
                    let d = round3(ext.x_dim.unwrap_or(0.2).max(0.01));
                    let h = round3(ext.y_dim.unwrap_or(0.2).max(0.01));
                    let center = g
                        .world_bbox
                        .map(|wb| wb.center())
                        .unwrap_or_else(|| g.placement.translation());
                    let pos = [
                        round3(center[0]),
                        round3(center[1]),
                        round3(center[2] - st_elev),
                    ];
                    return (
                        json!({
                            "position": pos,
                            "storey": st_id,
                            "rotation": [rot.0, rot.1, rot.2],
                        }),
                        json!({ "width": w, "depth": d, "height": h }),
                    );
                }
            }
            // Non-slanted extruded members (e.g. rotated curtain wall mullions):
            // prefer parametric profile dims over local_bbox/world AABB when available.
            if let (Some(xd), Some(yd)) = (ext.x_dim, ext.y_dim) {
                if ext.depth > 1e-4 && xd > 1e-4 && yd > 1e-4 {
                    let dir = vec3_normalize(ext.ext_dir_in_elem).unwrap_or([0.0, 0.0, 1.0]);
                    let (w_raw, d_raw, h_raw) = if dir[2].abs() > 0.9 {
                        (xd, yd, ext.depth)
                    } else if dir[0].abs() > 0.9 {
                        (ext.depth, xd, yd)
                    } else if dir[1].abs() > 0.9 {
                        (xd, ext.depth, yd)
                    } else {
                        (xd, yd, ext.depth)
                    };
                    let w = round3(w_raw);
                    let d = round3(d_raw);
                    let h = round3(h_raw);
                    let rot = g.placement.euler_angles();
                    let pos = if let Some(lb) = g.local_bbox {
                        let c_world = g.placement.transform_point(lb.center());
                        [
                            round3(c_world[0]),
                            round3(c_world[1]),
                            round3(c_world[2] - h * 0.5 - st_elev),
                        ]
                    } else {
                        let tr = g.placement.translation();
                        [round3(tr[0]), round3(tr[1]), round3(tr[2] - st_elev)]
                    };
                    return (
                        json!({
                            "position": pos,
                            "storey": st_id,
                            "rotation": [rot.0, rot.1, rot.2],
                        }),
                        json!({ "width": w, "depth": d, "height": h }),
                    );
                }
            }
        }
    }
    build_custom_placement_and_dims(geom, st_id, st_elev)
}

fn build_mep_spatial_placement_and_dims(
    geom: Option<&ElementGeometry>,
    st_id: &str,
    st_elev: f64,
) -> (Value, Value) {
    if let Some(g) = geom {
        if let Some(wb) = g.world_bbox {
            let ext = wb.extents();
            let w = round3(ext[0]);
            let d = round3(ext[1]);
            let h = round3(ext[2]);
            if w > 0.0 && d > 0.0 && h > 0.0 {
                let c = wb.center();
                let pos = [round3(c[0]), round3(c[1]), round3(wb.min[2] - st_elev)];
                return (
                    json!({
                        "position": pos,
                        "storey": st_id,
                        "rotation": [0.0, 0.0, 0.0],
                    }),
                    json!({ "width": w, "depth": d, "height": h }),
                );
            }
        }
    }
    build_custom_placement_and_dims(geom, st_id, st_elev)
}

fn build_fitting_placement_and_dims(
    model: &StepModel<'_>,
    graph: &IfcGraph,
    placements: &PlacementCache,
    fit_id: EntityId,
    geom: Option<&ElementGeometry>,
    st_id: &str,
    st_elev: f64,
) -> (Value, Value) {
    let ports = graph
        .elem_to_ports
        .get(&fit_id)
        .map(|v| v.as_slice())
        .unwrap_or(&[]);

    if ports.len() < 2 {
        return build_custom_placement_and_dims(geom, st_id, st_elev);
    }

    // Compute port-aligned junction from port axes
    let mut port_axes: Vec<([f64; 3], [f64; 3])> = Vec::with_capacity(ports.len());
    for &pid in ports {
        let pm = placements.resolve_element(model, pid);
        let p = pm.translation();
        let d = vec3_normalize(pm.z_axis()).or_else(|| vec3_normalize(pm.x_axis()));
        if let Some(dir) = d {
            port_axes.push((p, dir));
        }
    }

    let pos = if port_axes.len() >= 2 {
        let mut junctions: Vec<[f64; 3]> = Vec::new();
        for i in 0..port_axes.len() {
            for j in (i + 1)..port_axes.len() {
                let (p1, d1) = port_axes[i];
                let (p2, d2) = port_axes[j];
                let cross = vec3_cross(d1, d2);
                let denom = vec3_dot(cross, cross);
                if denom < 1e-4 {
                    junctions.push([
                        (p1[0] + p2[0]) * 0.5,
                        (p1[1] + p2[1]) * 0.5,
                        (p1[2] + p2[2]) * 0.5,
                    ]);
                } else {
                    let dp = [p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]];
                    let t = vec3_dot(vec3_cross(dp, d2), cross) / denom;
                    let s = vec3_dot(vec3_cross(dp, d1), cross) / denom;
                    let pt1 = [p1[0] + t * d1[0], p1[1] + t * d1[1], p1[2] + t * d1[2]];
                    let pt2 = [p2[0] + s * d2[0], p2[1] + s * d2[1], p2[2] + s * d2[2]];
                    junctions.push([
                        (pt1[0] + pt2[0]) * 0.5,
                        (pt1[1] + pt2[1]) * 0.5,
                        (pt1[2] + pt2[2]) * 0.5,
                    ]);
                }
            }
        }
        let n_j = junctions.len() as f64;
        let avg_j = junctions.iter().fold([0.0; 3], |acc, v| {
            [acc[0] + v[0] / n_j, acc[1] + v[1] / n_j, acc[2] + v[2] / n_j]
        });
        let n_p = port_axes.len() as f64;
        let mid = port_axes.iter().fold([0.0; 3], |acc, (p, _)| {
            [acc[0] + p[0] / n_p, acc[1] + p[1] / n_p, acc[2] + p[2] / n_p]
        });
        let dist = vec3_norm([avg_j[0] - mid[0], avg_j[1] - mid[1], avg_j[2] - mid[2]]);
        let chosen = if dist <= 2.0 { avg_j } else { mid };
        [
            round3(chosen[0]),
            round3(chosen[1]),
            round3(chosen[2] - st_elev),
        ]
    } else {
        let tr = geom
            .map(|g| g.placement.translation())
            .unwrap_or([0.0, 0.0, 0.0]);
        [round3(tr[0]), round3(tr[1]), round3(tr[2] - st_elev)]
    };

    let mut rot = geom
        .map(|g| g.placement.euler_angles())
        .unwrap_or((0.0, 0.0, 0.0));

    // Check vertical drop port orientation
    if let Some((_, vert_d)) = port_axes.iter().find(|(_, d)| d[2].abs() > 0.7) {
        let sign = if vert_d[2] < 0.0 { -1.0 } else { 1.0 };
        let pitch_rad = sign * std::f64::consts::FRAC_PI_2;
        let yaw_rad = port_axes
            .iter()
            .find(|(_, d)| d[2].abs() <= 0.7)
            .and_then(|(_, hd)| {
                let nh = hd[0].hypot(hd[1]);
                if nh > 1e-4 {
                    Some(hd[1].atan2(hd[0]))
                } else {
                    None
                }
            })
            .unwrap_or(rot.2);
        rot = (0.0, round4(pitch_rad), round4(yaw_rad));
    }

    let dims = if let Some(lb) = geom.and_then(|g| g.local_bbox) {
        let ext = lb.extents();
        let w = round3(ext[0]);
        let d = round3(ext[1]);
        let h = round3(ext[2]);
        if w > 0.0 && d > 0.0 && h > 0.0 {
            json!({ "width": w, "depth": d, "height": h })
        } else {
            json!({ "width": 0.2, "depth": 0.2, "height": 0.2 })
        }
    } else {
        json!({ "width": 0.2, "depth": 0.2, "height": 0.2 })
    };

    (
        json!({
            "position": pos,
            "storey": st_id,
            "rotation": [rot.0, rot.1, rot.2],
        }),
        dims,
    )
}

/// Convert uppercase STEP type name like "IFCWALLSTANDARDCASE" -> "IfcWallStandardCase" for common types.
fn pascal_ifc_name(upper: &str) -> String {
    match upper.to_ascii_uppercase().as_str() {
        "IFCWALL" => "IfcWall",
        "IFCWALLSTANDARDCASE" => "IfcWallStandardCase",
        "IFCCURTAINWALL" => "IfcCurtainWall",
        "IFCCOLUMN" => "IfcColumn",
        "IFCBEAM" => "IfcBeam",
        "IFCSLAB" => "IfcSlab",
        "IFCROOF" => "IfcRoof",
        "IFCDOOR" => "IfcDoor",
        "IFCWINDOW" => "IfcWindow",
        "IFCCOVERING" => "IfcCovering",
        "IFCFOOTING" => "IfcFooting",
        "IFCPILE" => "IfcPile",
        "IFCSTAIR" => "IfcStair",
        "IFCSTAIRFLIGHT" => "IfcStairFlight",
        "IFCRAMP" => "IfcRamp",
        "IFCRAMPFLIGHT" => "IfcRampFlight",
        "IFCRAILING" => "IfcRailing",
        "IFCMEMBER" => "IfcMember",
        "IFCPLATE" => "IfcPlate",
        "IFCCHIMNEY" => "IfcChimney",
        "IFCBUILDINGELEMENTPROXY" => "IfcBuildingElementProxy",
        "IFCBUILDINGELEMENTPART" => "IfcBuildingElementPart",
        "IFCDISCRETEACCESSORY" => "IfcDiscreteAccessory",
        "IFCFURNISHINGELEMENT" => "IfcFurnishingElement",
        "IFCFURNITURE" => "IfcFurniture",
        "IFCDUCTSEGMENT" => "IfcDuctSegment",
        "IFCPIPESEGMENT" => "IfcPipeSegment",
        "IFCFLOWSEGMENT" => "IfcFlowSegment",
        "IFCDUCTFITTING" => "IfcDuctFitting",
        "IFCPIPEFITTING" => "IfcPipeFitting",
        "IFCFLOWFITTING" => "IfcFlowFitting",
        "IFCAIRTERMINAL" => "IfcAirTerminal",
        "IFCSANITARYTERMINAL" => "IfcSanitaryTerminal",
        "IFCFLOWTERMINAL" => "IfcFlowTerminal",
        "IFCFLOWCONTROLLER" => "IfcFlowController",
        "IFCVALVE" => "IfcValve",
        "IFCDAMPER" => "IfcDamper",
        "IFCDISTRIBUTIONCONTROLELEMENT" => "IfcDistributionControlElement",
        "IFCENERGYCONVERSIONDEVICE" => "IfcEnergyConversionDevice",
        "IFCFLOWMOVINGDEVICE" => "IfcFlowMovingDevice",
        "IFCDISTRIBUTIONFLOWELEMENT" => "IfcDistributionFlowElement",
        "IFCDISTRIBUTIONELEMENT" => "IfcDistributionElement",
        "IFCFLOWSTORAGEDEVICE" => "IfcFlowStorageDevice",
        "IFCFLOWTREATMENTDEVICE" => "IfcFlowTreatmentDevice",
        "IFCELEMENTASSEMBLY" => "IfcElementAssembly",
        "IFCTRACKELEMENT" => "IfcTrackElement",
        "IFCEARTHWORKSFILL" => "IfcEarthworksFill",
        "IFCEARTHWORKSCUT" => "IfcEarthworksCut",
        "IFCEARTHWORKSELEMENT" => "IfcEarthworksElement",
        "IFCBRIDGE" => "IfcBridge",
        "IFCBRIDGEPART" => "IfcBridgePart",
        "IFCROAD" => "IfcRoad",
        "IFCROADPART" => "IfcRoadPart",
        "IFCALIGNMENT" => "IfcAlignment",
        "IFCRAILWAY" => "IfcRailway",
        "IFCRAILWAYPART" => "IfcRailwayPart",
        "IFCRETAININGWALL" => "IfcRetainingWall",
        "IFCFACILITY" => "IfcFacility",
        "IFCFACILITYPART" => "IfcFacilityPart",
        "IFCMARINEFACILITY" => "IfcMarineFacility",
        "IFCSPATIALZONE" => "IfcSpatialZone",
        "IFCEXTERNALSPATIALELEMENT" => "IfcExternalSpatialElement",
        "IFCPAVEMENT" => "IfcPavement",
        "IFCKERB" => "IfcKerb",
        "IFCCOURSE" => "IfcCourse",
        other => {
            if let Some(rest) = other.strip_prefix("IFC") {
                let mut s = String::from("Ifc");
                let mut chars = rest.chars();
                if let Some(first) = chars.next() {
                    s.push(first.to_ascii_uppercase());
                    for c in chars {
                        s.push(c.to_ascii_lowercase());
                    }
                }
                return s;
            }
            return other.to_string();
        }
    }
    .to_string()
}

#[inline]
fn round2(v: f64) -> f64 {
    let r = (v * 100.0).round() / 100.0;
    if r == 0.0 { 0.0 } else { r }
}

#[inline]
fn round3(v: f64) -> f64 {
    let r = (v * 1000.0).round() / 1000.0;
    if r == 0.0 { 0.0 } else { r }
}

#[inline]
fn round4(v: f64) -> f64 {
    let r = (v * 10000.0).round() / 10000.0;
    if r == 0.0 { 0.0 } else { r }
}
