use crate::cost::{generate_boq, PriceCatalog};
use crate::qto::calculate_qto;
use crate::spatial::ResolvedManifest;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DiffElementEntry {
    pub class: String,
    pub tag: String,
    pub storey: String,
    pub summary: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DiffModifiedEntry {
    pub class: String,
    pub tag: String,
    pub storey: String,
    pub changes: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct QtoDelta {
    pub concrete_m3_before: f64,
    pub concrete_m3_after: f64,
    pub concrete_m3_delta: f64,
    pub formwork_m2_before: f64,
    pub formwork_m2_after: f64,
    pub formwork_m2_delta: f64,
    pub rebar_kg_before: f64,
    pub rebar_kg_after: f64,
    pub rebar_kg_delta: f64,
    pub slab_area_m2_before: f64,
    pub slab_area_m2_after: f64,
    pub slab_area_m2_delta: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct BoqDelta {
    pub currency: String,
    pub direct_cost_before: f64,
    pub direct_cost_after: f64,
    pub direct_cost_delta: f64,
    pub grand_total_before: f64,
    pub grand_total_after: f64,
    pub grand_total_delta: f64,
    pub grand_total_pct: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct DiffReport {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub base_project: String,
    pub target_project: String,
    pub added: Vec<DiffElementEntry>,
    pub removed: Vec<DiffElementEntry>,
    pub modified: Vec<DiffModifiedEntry>,
    pub qto_delta: QtoDelta,
    pub boq_delta: BoqDelta,
}

#[derive(Clone)]
struct ElemSnapshot {
    class: String,
    tag: String,
    storey: String,
    summary: String,
    fields: BTreeMap<String, String>,
}

fn collect_snapshots(m: &ResolvedManifest) -> BTreeMap<(String, String), ElemSnapshot> {
    let mut map = BTreeMap::new();

    for c in &m.columns {
        let mut fields = BTreeMap::new();
        fields.insert("storey".into(), c.storey.clone());
        fields.insert("x".into(), format!("{:.3}", c.x));
        fields.insert("y".into(), format!("{:.3}", c.y));
        fields.insert("z".into(), format!("{:.3}", c.z));
        fields.insert("width".into(), format!("{:.3}", c.width));
        fields.insert("depth".into(), format!("{:.3}", c.depth));
        fields.insert("height".into(), format!("{:.3}", c.height));
        fields.insert("material".into(), c.material.clone());
        map.insert(
            ("IfcColumn".into(), c.tag.clone()),
            ElemSnapshot {
                class: "IfcColumn".into(),
                tag: c.tag.clone(),
                storey: c.storey.clone(),
                summary: format!("{:.2}x{:.2}x{:.2}m @ ({:.2},{:.2})", c.width, c.depth, c.height, c.x, c.y),
                fields,
            },
        );
    }

    for b in &m.beams {
        let mut fields = BTreeMap::new();
        fields.insert("storey".into(), b.storey.clone());
        fields.insert("length".into(), format!("{:.3}", b.length));
        fields.insert("width".into(), format!("{:.3}", b.width));
        fields.insert("depth".into(), format!("{:.3}", b.depth));
        fields.insert("material".into(), b.material.clone());
        map.insert(
            ("IfcBeam".into(), b.tag.clone()),
            ElemSnapshot {
                class: "IfcBeam".into(),
                tag: b.tag.clone(),
                storey: b.storey.clone(),
                summary: format!("{:.2}x{:.2}m L={:.2}m", b.width, b.depth, b.length),
                fields,
            },
        );
    }

    for w in &m.walls {
        let mut fields = BTreeMap::new();
        fields.insert("storey".into(), w.storey.clone());
        fields.insert("length".into(), format!("{:.3}", w.length));
        fields.insert("height".into(), format!("{:.3}", w.height));
        fields.insert("thickness".into(), format!("{:.3}", w.thickness));
        fields.insert("material".into(), w.material.clone());
        map.insert(
            ("IfcWall".into(), w.tag.clone()),
            ElemSnapshot {
                class: "IfcWall".into(),
                tag: w.tag.clone(),
                storey: w.storey.clone(),
                summary: format!("L={:.2}m H={:.2}m t={:.2}m", w.length, w.height, w.thickness),
                fields,
            },
        );
    }

    for s in &m.slabs {
        let mut fields = BTreeMap::new();
        fields.insert("storey".into(), s.storey.clone());
        fields.insert("area".into(), format!("{:.3}", s.area));
        fields.insert("thickness".into(), format!("{:.3}", s.thickness));
        fields.insert("elevation".into(), format!("{:.3}", s.elevation));
        fields.insert("material".into(), s.material.clone());
        map.insert(
            ("IfcSlab".into(), s.tag.clone()),
            ElemSnapshot {
                class: "IfcSlab".into(),
                tag: s.tag.clone(),
                storey: s.storey.clone(),
                summary: format!("A={:.2}m² t={:.2}m", s.area, s.thickness),
                fields,
            },
        );
    }

    for sp in &m.spaces {
        let mut fields = BTreeMap::new();
        fields.insert("storey".into(), sp.storey.clone());
        fields.insert("name".into(), sp.name.clone());
        fields.insert("area".into(), format!("{:.3}", sp.area));
        fields.insert("height".into(), format!("{:.3}", sp.height));
        map.insert(
            ("IfcSpace".into(), sp.tag.clone()),
            ElemSnapshot {
                class: "IfcSpace".into(),
                tag: sp.tag.clone(),
                storey: sp.storey.clone(),
                summary: format!("{} A={:.2}m² H={:.2}m", sp.name, sp.area, sp.height),
                fields,
            },
        );
    }

    for r in &m.roofs {
        let mut fields = BTreeMap::new();
        fields.insert("storey".into(), r.storey.clone());
        fields.insert("roof_type".into(), r.roof_type.clone());
        fields.insert("pitch_deg".into(), format!("{:.2}", r.pitch_deg));
        fields.insert("actual_area".into(), format!("{:.3}", r.actual_area));
        map.insert(
            ("IfcRoof".into(), r.tag.clone()),
            ElemSnapshot {
                class: "IfcRoof".into(),
                tag: r.tag.clone(),
                storey: r.storey.clone(),
                summary: format!("{} {:.1}° A={:.2}m²", r.roof_type, r.pitch_deg, r.actual_area),
                fields,
            },
        );
    }

    for st in &m.stairs {
        let mut fields = BTreeMap::new();
        fields.insert("storey".into(), st.storey.clone());
        fields.insert("width".into(), format!("{:.3}", st.width));
        fields.insert("total_risers".into(), st.total_risers.to_string());
        map.insert(
            ("IfcStair".into(), st.tag.clone()),
            ElemSnapshot {
                class: "IfcStair".into(),
                tag: st.tag.clone(),
                storey: st.storey.clone(),
                summary: format!("W={:.2}m {} risers", st.width, st.total_risers),
                fields,
            },
        );
    }

    for op in &m.openings {
        let mut fields = BTreeMap::new();
        fields.insert("storey".into(), op.storey.clone());
        fields.insert("width".into(), format!("{:.3}", op.width));
        fields.insert("height".into(), format!("{:.3}", op.height));
        fields.insert("host_wall".into(), op.host_wall.clone().unwrap_or_default());
        map.insert(
            (op.class.clone(), op.tag.clone()),
            ElemSnapshot {
                class: op.class.clone(),
                tag: op.tag.clone(),
                storey: op.storey.clone(),
                summary: format!("{:.2}x{:.2}m", op.width, op.height),
                fields,
            },
        );
    }

    map
}

pub fn diff_manifests(
    base: &ResolvedManifest,
    target: &ResolvedManifest,
    catalog: Option<&PriceCatalog>,
) -> DiffReport {
    let base_map = collect_snapshots(base);
    let target_map = collect_snapshots(target);

    let mut added = Vec::new();
    let mut removed = Vec::new();
    let mut modified = Vec::new();

    for (key, t_snap) in &target_map {
        match base_map.get(key) {
            None => {
                added.push(DiffElementEntry {
                    class: t_snap.class.clone(),
                    tag: t_snap.tag.clone(),
                    storey: t_snap.storey.clone(),
                    summary: t_snap.summary.clone(),
                });
            }
            Some(b_snap) => {
                let mut changes = Vec::new();
                for (fname, t_val) in &t_snap.fields {
                    if let Some(b_val) = b_snap.fields.get(fname) {
                        if b_val != t_val {
                            changes.push(format!("{}: {} -> {}", fname, b_val, t_val));
                        }
                    }
                }
                if !changes.is_empty() {
                    modified.push(DiffModifiedEntry {
                        class: t_snap.class.clone(),
                        tag: t_snap.tag.clone(),
                        storey: t_snap.storey.clone(),
                        changes,
                    });
                }
            }
        }
    }

    for (key, b_snap) in &base_map {
        if !target_map.contains_key(key) {
            removed.push(DiffElementEntry {
                class: b_snap.class.clone(),
                tag: b_snap.tag.clone(),
                storey: b_snap.storey.clone(),
                summary: b_snap.summary.clone(),
            });
        }
    }

    let qto_base = calculate_qto(base);
    let qto_target = calculate_qto(target);
    let qto_delta = QtoDelta {
        concrete_m3_before: qto_base.total_concrete_m3,
        concrete_m3_after: qto_target.total_concrete_m3,
        concrete_m3_delta: qto_target.total_concrete_m3 - qto_base.total_concrete_m3,
        formwork_m2_before: qto_base.total_formwork_m2,
        formwork_m2_after: qto_target.total_formwork_m2,
        formwork_m2_delta: qto_target.total_formwork_m2 - qto_base.total_formwork_m2,
        rebar_kg_before: qto_base.total_rebar_kg,
        rebar_kg_after: qto_target.total_rebar_kg,
        rebar_kg_delta: qto_target.total_rebar_kg - qto_base.total_rebar_kg,
        slab_area_m2_before: qto_base.total_slab_area_m2,
        slab_area_m2_after: qto_target.total_slab_area_m2,
        slab_area_m2_delta: qto_target.total_slab_area_m2 - qto_base.total_slab_area_m2,
    };

    let boq_base = generate_boq(&qto_base, catalog, None);
    let boq_target = generate_boq(&qto_target, catalog, None);
    let grand_delta = boq_target.grand_total - boq_base.grand_total;
    let grand_pct = if boq_base.grand_total.abs() > 1e-6 {
        (grand_delta / boq_base.grand_total) * 100.0
    } else {
        0.0
    };
    let boq_delta = BoqDelta {
        currency: boq_target.currency,
        direct_cost_before: boq_base.direct_cost,
        direct_cost_after: boq_target.direct_cost,
        direct_cost_delta: boq_target.direct_cost - boq_base.direct_cost,
        grand_total_before: boq_base.grand_total,
        grand_total_after: boq_target.grand_total,
        grand_total_delta: grand_delta,
        grand_total_pct: grand_pct,
    };

    DiffReport {
        schema_version: crate::default_json_schema_version(),
        base_project: base.project_name.clone(),
        target_project: target.project_name.clone(),
        added,
        removed,
        modified,
        qto_delta,
        boq_delta,
    }
}

pub fn format_diff_markdown(report: &DiffReport) -> String {
    let mut md = String::new();
    md.push_str(&format!(
        "# deBIM Diff Report: `{}` -> `{}`\n\n",
        report.base_project, report.target_project
    ));
    md.push_str(&format!(
        "**Elements:** +{} added | -{} removed | ~{} modified\n\n",
        report.added.len(),
        report.removed.len(),
        report.modified.len()
    ));

    md.push_str("## QTO & BOQ Impact\n\n");
    md.push_str("| Metric | Before | After | Delta |\n");
    md.push_str("|---|---:|---:|---:|\n");
    md.push_str(&format!(
        "| Concrete (m³) | {:.2} | {:.2} | {:+.2} |\n",
        report.qto_delta.concrete_m3_before,
        report.qto_delta.concrete_m3_after,
        report.qto_delta.concrete_m3_delta
    ));
    md.push_str(&format!(
        "| Formwork (m²) | {:.2} | {:.2} | {:+.2} |\n",
        report.qto_delta.formwork_m2_before,
        report.qto_delta.formwork_m2_after,
        report.qto_delta.formwork_m2_delta
    ));
    md.push_str(&format!(
        "| Rebar (kg) | {:.2} | {:.2} | {:+.2} |\n",
        report.qto_delta.rebar_kg_before,
        report.qto_delta.rebar_kg_after,
        report.qto_delta.rebar_kg_delta
    ));
    md.push_str(&format!(
        "| BOQ Grand Total ({}) | {:.2} | {:.2} | {:+.2} ({:+.1}%) |\n\n",
        report.boq_delta.currency,
        report.boq_delta.grand_total_before,
        report.boq_delta.grand_total_after,
        report.boq_delta.grand_total_delta,
        report.boq_delta.grand_total_pct
    ));

    if !report.added.is_empty() {
        md.push_str("## Added Elements\n\n");
        for e in &report.added {
            md.push_str(&format!("- `+` **{}** `{}` ({}): {}\n", e.class, e.tag, e.storey, e.summary));
        }
        md.push('\n');
    }

    if !report.removed.is_empty() {
        md.push_str("## Removed Elements\n\n");
        for e in &report.removed {
            md.push_str(&format!("- `-` **{}** `{}` ({}): {}\n", e.class, e.tag, e.storey, e.summary));
        }
        md.push('\n');
    }

    if !report.modified.is_empty() {
        md.push_str("## Modified Elements\n\n");
        for e in &report.modified {
            md.push_str(&format!(
                "- `~` **{}** `{}` ({}): {}\n",
                e.class,
                e.tag,
                e.storey,
                e.changes.join(", ")
            ));
        }
        md.push('\n');
    }

    md
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ast::ProjectManifest;
    use crate::spatial::resolve_manifest;

    #[test]
    fn test_diff_manifests_elements_qto_and_boq() {
        let v1_yaml = r#"
project: { name: "House v1" }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.0 }]
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
elements:
  - class: IfcColumn
    tag: C1
    profile: { width: 0.25, depth: 0.25 }
    placement: { grid: ["1", "A"], storey: L1 }
  - class: IfcColumn
    tag: C2
    profile: { width: 0.25, depth: 0.25 }
    placement: { grid: ["2", "A"], storey: L1 }
"#;
        let v2_yaml = r#"
project: { name: "House v2" }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.5 }]
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
elements:
  - class: IfcColumn
    tag: C1
    profile: { width: 0.30, depth: 0.30 }
    placement: { grid: ["1", "A"], storey: L1 }
  - class: IfcColumn
    tag: C3
    profile: { width: 0.25, depth: 0.25 }
    placement: { grid: ["2", "B"], storey: L1 }
"#;
        let m1: ProjectManifest = serde_yaml::from_str(v1_yaml).unwrap();
        let m2: ProjectManifest = serde_yaml::from_str(v2_yaml).unwrap();
        let report = diff_manifests(&resolve_manifest(&m1), &resolve_manifest(&m2), None);

        assert_eq!(report.added.len(), 1);
        assert_eq!(report.added[0].tag, "C3");
        assert_eq!(report.removed.len(), 1);
        assert_eq!(report.removed[0].tag, "C2");
        assert_eq!(report.modified.len(), 1);
        assert_eq!(report.modified[0].tag, "C1");
        assert!(report.qto_delta.concrete_m3_delta > 0.0);
        assert!(report.boq_delta.grand_total_delta > 0.0);

        let md = format_diff_markdown(&report);
        assert!(md.contains("deBIM Diff Report"));
        assert!(md.contains("`C3`"));
        assert!(md.contains("`C2`"));
        assert!(md.contains("`C1`"));
    }
}
