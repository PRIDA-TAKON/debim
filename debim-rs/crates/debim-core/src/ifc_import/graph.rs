use std::collections::HashMap;

use super::step_parser::{parse_arg_list, EntityId, StepModel, StepValue};

#[derive(Debug, Clone)]
pub struct StoreyInfo {
    pub entity_id: Option<EntityId>,
    pub id: String,
    pub name: String,
    pub elevation: f64,
}

#[derive(Debug, Default)]
pub struct IfcGraph {
    pub storeys: Vec<StoreyInfo>,
    /// Storey entity_id -> index in `storeys`
    pub storey_entity_to_idx: HashMap<EntityId, usize>,
    /// Element entity_id -> index in `storeys`
    pub elem_to_storey: HashMap<EntityId, usize>,
    /// Child element -> Parent aggregating object (from IfcRelAggregates)
    pub parent_aggregate: HashMap<EntityId, EntityId>,
    /// IfcOpeningElement -> Host IfcBuildingElement (from IfcRelVoidsElement)
    pub void_to_host: HashMap<EntityId, EntityId>,
    /// IfcDoor / IfcWindow -> Host IfcWall or IfcRoof ONLY (P4 rule: never swallow IfcCurtainWall)
    pub fill_to_host: HashMap<EntityId, EntityId>,
    /// Element -> Connected IfcDistributionPort entity IDs
    pub elem_to_ports: HashMap<EntityId, Vec<EntityId>>,
    /// Element or Type -> PropertySet / ElementQuantity entity IDs
    pub elem_to_psets: HashMap<EntityId, Vec<EntityId>>,
    /// Element -> IfcTypeObject entity ID
    pub elem_to_type: HashMap<EntityId, EntityId>,
    /// Element or Type -> MaterialSelect entity ID
    pub elem_to_material: HashMap<EntityId, EntityId>,
}

impl IfcGraph {
    /// Build all O(1) lookup indices in a single pass over relationship entities.
    pub fn build(model: &StepModel<'_>) -> Self {
        let mut g = IfcGraph::default();
        let scale = model.length_scale;

        // 1. Storeys
        let storey_ids = model.ids_by_exact_type("IFCBUILDINGSTOREY");
        if storey_ids.is_empty() {
            g.storeys.push(StoreyInfo {
                entity_id: None,
                id: "GL".to_string(),
                name: "Ground Floor".to_string(),
                elevation: 0.0,
            });
        } else {
            for (idx, &sid) in storey_ids.iter().enumerate() {
                let args = model.parse_args(sid);
                let raw_name = args
                    .get(2)
                    .and_then(|v| v.as_str())
                    .filter(|s| !s.is_empty());
                let s_name = raw_name
                    .map(|s| s.to_string())
                    .unwrap_or_else(|| format!("Storey_{}", idx + 1));
                let s_id = raw_name
                    .map(|s| s.to_string())
                    .unwrap_or_else(|| format!("S_{}", idx + 1));
                // IFCBUILDINGSTOREY attr 9 is Elevation
                let raw_elev = args.get(9).and_then(|v| v.as_f64()).unwrap_or(0.0);
                let mut elev = raw_elev * scale;
                // Parity with Python heuristic if unit wasn't scaled but raw > 500
                if (scale - 1.0).abs() < 1e-9 && elev > 500.0 {
                    elev /= 1000.0;
                }
                let round_elev = (elev * 1000.0).round() / 1000.0;
                let s_idx = g.storeys.len();
                g.storeys.push(StoreyInfo {
                    entity_id: Some(sid),
                    id: s_id,
                    name: s_name,
                    elevation: round_elev,
                });
                g.storey_entity_to_idx.insert(sid, s_idx);
            }
        }

        // 2. IfcRelContainedInSpatialStructure(GlobalId, OwnerHistory, Name, Desc, RelatedElements[4], RelatingStructure[5])
        for &rel_id in model.ids_by_exact_type("IFCRELCONTAINEDINSPATIALSTRUCTURE") {
            let args = model.parse_args(rel_id);
            let relating = match args.get(5).and_then(|v| v.as_ref()) {
                Some(r) => r,
                None => continue,
            };
            if let Some(&s_idx) = g.storey_entity_to_idx.get(&relating) {
                if let Some(list) = args.get(4).and_then(|v| v.as_list()) {
                    for item in list {
                        if let Some(eid) = item.as_ref() {
                            g.elem_to_storey.insert(eid, s_idx);
                        }
                    }
                }
            }
        }

        // 3. IfcRelAggregates(GlobalId, OwnerHistory, Name, Desc, RelatingObject[4], RelatedObjects[5])
        for &rel_id in model.ids_by_exact_type("IFCRELAGGREGATES") {
            let args = model.parse_args(rel_id);
            let relating = match args.get(4).and_then(|v| v.as_ref()) {
                Some(r) => r,
                None => continue,
            };
            if let Some(list) = args.get(5).and_then(|v| v.as_list()) {
                for item in list {
                    if let Some(cid) = item.as_ref() {
                        g.parent_aggregate.insert(cid, relating);
                        if let Some(&s_idx) = g.storey_entity_to_idx.get(&relating) {
                            g.elem_to_storey.entry(cid).or_insert(s_idx);
                        }
                    }
                }
            }
        }

        // 4. IfcRelVoidsElement(GlobalId, OwnerHistory, Name, Desc, RelatingBuildingElement[4], RelatedOpeningElement[5])
        for &rel_id in model.ids_by_exact_type("IFCRELVOIDSELEMENT") {
            let args = model.parse_args(rel_id);
            let host = args.get(4).and_then(|v| v.as_ref());
            let opening = args.get(5).and_then(|v| v.as_ref());
            if let (Some(h), Some(o)) = (host, opening) {
                g.void_to_host.insert(o, h);
            }
        }

        // 5. IfcRelFillsElement(GlobalId, OwnerHistory, Name, Desc, RelatingOpeningElement[4], RelatedBuildingElement[5])
        // P4 Rule: ONLY nest under actual IfcWall* or IfcRoof, NEVER swallow IfcCurtainWall hosted doors/windows!
        for &rel_id in model.ids_by_exact_type("IFCRELFILLSELEMENT") {
            let args = model.parse_args(rel_id);
            let opening = args.get(4).and_then(|v| v.as_ref());
            let filling = args.get(5).and_then(|v| v.as_ref());
            if let (Some(o), Some(f)) = (opening, filling) {
                if let Some(&host_id) = g.void_to_host.get(&o) {
                    if let Some(host_ent) = model.get(host_id) {
                        let ht = host_ent.type_name.to_ascii_uppercase();
                        if is_wall_or_roof_host(&ht) {
                            g.fill_to_host.insert(f, host_id);
                        }
                    }
                }
            }
        }

        // 6. IfcRelConnectsPortToElement(GlobalId, OwnerHistory, Name, Desc, RelatingPort[4], RelatedElement[5])
        for &rel_id in model.ids_by_exact_type("IFCRELCONNECTSPORTTOELEMENT") {
            let args = model.parse_args(rel_id);
            let port = args.get(4).and_then(|v| v.as_ref());
            let elem = args.get(5).and_then(|v| v.as_ref());
            if let (Some(p), Some(e)) = (port, elem) {
                if let Some(pe) = model.get(p) {
                    if pe.type_name.eq_ignore_ascii_case("IFCDISTRIBUTIONPORT") {
                        g.elem_to_ports.entry(e).or_default().push(p);
                    }
                }
            }
        }

        // IFC4 ports may also be nested via IfcRelNests(GlobalId, OwnerHistory, Name, Desc, RelatingObject[4], RelatedObjects[5])
        for &rel_id in model.ids_by_exact_type("IFCRELNESTS") {
            let args = model.parse_args(rel_id);
            let elem = match args.get(4).and_then(|v| v.as_ref()) {
                Some(e) => e,
                None => continue,
            };
            if let Some(list) = args.get(5).and_then(|v| v.as_list()) {
                for item in list {
                    if let Some(pid) = item.as_ref() {
                        if let Some(pe) = model.get(pid) {
                            if pe.type_name.eq_ignore_ascii_case("IFCDISTRIBUTIONPORT") {
                                let entry = g.elem_to_ports.entry(elem).or_default();
                                if !entry.contains(&pid) {
                                    entry.push(pid);
                                }
                            }
                        }
                    }
                }
            }
        }

        // 7. IfcRelDefinesByProperties(GlobalId, OwnerHistory, Name, Desc, RelatedObjects[4], RelatingPropertyDefinition[5])
        for &rel_id in model.ids_by_exact_type("IFCRELDEFINESBYPROPERTIES") {
            let args = model.parse_args(rel_id);
            let pdef = match args.get(5).and_then(|v| v.as_ref()) {
                Some(p) => p,
                None => continue,
            };
            if let Some(list) = args.get(4).and_then(|v| v.as_list()) {
                for item in list {
                    if let Some(eid) = item.as_ref() {
                        g.elem_to_psets.entry(eid).or_default().push(pdef);
                    }
                }
            }
        }

        // 8. IfcRelDefinesByType(GlobalId, OwnerHistory, Name, Desc, RelatedObjects[4], RelatingType[5])
        for &rel_id in model.ids_by_exact_type("IFCRELDEFINESBYTYPE") {
            let args = model.parse_args(rel_id);
            let rtype = match args.get(5).and_then(|v| v.as_ref()) {
                Some(t) => t,
                None => continue,
            };
            if let Some(list) = args.get(4).and_then(|v| v.as_list()) {
                for item in list {
                    if let Some(eid) = item.as_ref() {
                        g.elem_to_type.insert(eid, rtype);
                    }
                }
            }
        }

        // 9. IfcRelAssociatesMaterial(GlobalId, OwnerHistory, Name, Desc, RelatedObjects[4], RelatingMaterial[5])
        for &rel_id in model.ids_by_exact_type("IFCRELASSOCIATESMATERIAL") {
            let args = model.parse_args(rel_id);
            let rmat = match args.get(5).and_then(|v| v.as_ref()) {
                Some(m) => m,
                None => continue,
            };
            if let Some(list) = args.get(4).and_then(|v| v.as_list()) {
                for item in list {
                    if let Some(eid) = item.as_ref() {
                        g.elem_to_material.entry(eid).or_insert(rmat);
                    }
                }
            }
        }

        g
    }

    /// Resolve the storey index for an element, walking up `IfcRelAggregates` if needed.
    pub fn storey_index(&self, elem_id: EntityId) -> usize {
        if let Some(&idx) = self.elem_to_storey.get(&elem_id) {
            return idx;
        }
        // Walk up aggregate chain (max 8 hops to prevent cycles)
        let mut cur = elem_id;
        for _ in 0..8 {
            if let Some(&parent) = self.parent_aggregate.get(&cur) {
                if let Some(&idx) = self.storey_entity_to_idx.get(&parent) {
                    return idx;
                }
                if let Some(&idx) = self.elem_to_storey.get(&parent) {
                    return idx;
                }
                cur = parent;
            } else {
                break;
            }
        }
        0
    }

    pub fn storey_info(&self, elem_id: EntityId) -> &StoreyInfo {
        &self.storeys[self.storey_index(elem_id)]
    }

    /// Resolve a property value by searching the element's (and its type's) PropertySets / Quantities.
    pub fn get_pset_value<'a>(
        &self,
        model: &'a StepModel<'a>,
        elem_id: EntityId,
        pset_names: &[&str],
        prop_name: &str,
    ) -> Option<StepValue<'a>> {
        // Check instance psets first
        if let Some(pset_ids) = self.elem_to_psets.get(&elem_id) {
            if let Some(val) = find_prop_in_psets(model, pset_ids, pset_names, prop_name) {
                return Some(val);
            }
        }
        // Check type psets (IfcTypeObject.HasPropertySets is attr 5)
        if let Some(&type_id) = self.elem_to_type.get(&elem_id) {
            if let Some(pset_ids) = self.elem_to_psets.get(&type_id) {
                if let Some(val) = find_prop_in_psets(model, pset_ids, pset_names, prop_name) {
                    return Some(val);
                }
            }
            if let Some(StepValue::List(has_psets)) = model.get_arg(type_id, 5) {
                let ids: Vec<EntityId> = has_psets.iter().filter_map(|v| v.as_ref()).collect();
                if let Some(val) = find_prop_in_psets(model, &ids, pset_names, prop_name) {
                    return Some(val);
                }
            }
        }
        None
    }

    /// Resolve material name for an element (instance-level or type-level).
    pub fn get_material_name(&self, model: &StepModel<'_>, elem_id: EntityId) -> Option<String> {
        if let Some(&mat_id) = self.elem_to_material.get(&elem_id) {
            if let Some(name) = extract_material_name(model, mat_id) {
                return Some(name);
            }
        }
        if let Some(&type_id) = self.elem_to_type.get(&elem_id) {
            if let Some(&mat_id) = self.elem_to_material.get(&type_id) {
                if let Some(name) = extract_material_name(model, mat_id) {
                    return Some(name);
                }
            }
        }
        None
    }
}

/// P4 rule: only concrete IfcWall* or IfcRoof can act as nested opening hosts.
/// IfcCurtainWall is explicitly excluded so doors/windows on curtain walls are never swallowed.
#[inline]
pub fn is_wall_or_roof_host(upper_type: &str) -> bool {
    matches!(
        upper_type,
        "IFCWALL" | "IFCWALLSTANDARDCASE" | "IFCWALLELEMENTEDCASE" | "IFCROOF"
    )
}

fn find_prop_in_psets<'a>(
    model: &'a StepModel<'a>,
    pset_ids: &[EntityId],
    pset_names: &[&str],
    prop_name: &str,
) -> Option<StepValue<'a>> {
    for &pid in pset_ids {
        let ent = match model.get(pid) {
            Some(e) => e,
            None => continue,
        };
        let tname = ent.type_name.to_ascii_uppercase();
        let args = parse_arg_list(ent.raw_args);
        let name = args.get(2).and_then(|v| v.as_str()).unwrap_or("");
        let name_matches = pset_names.is_empty()
            || pset_names.iter().any(|p| p.eq_ignore_ascii_case(name));
        if !name_matches {
            continue;
        }

        if tname == "IFCPROPERTYSET" {
            // HasProperties is attr 4
            if let Some(props) = args.get(4).and_then(|v| v.as_list()) {
                for p in props {
                    if let Some(prop_id) = p.as_ref() {
                        if let Some(val) = read_single_property(model, prop_id, prop_name) {
                            return Some(val);
                        }
                    }
                }
            }
        } else if tname == "IFCELEMENTQUANTITY" {
            // Quantities is attr 5
            if let Some(quants) = args.get(5).and_then(|v| v.as_list()) {
                for q in quants {
                    if let Some(qid) = q.as_ref() {
                        if let Some(val) = read_physical_quantity(model, qid, prop_name) {
                            return Some(val);
                        }
                    }
                }
            }
        }
    }
    None
}

fn read_single_property<'a>(
    model: &'a StepModel<'a>,
    prop_id: EntityId,
    target_name: &str,
) -> Option<StepValue<'a>> {
    let ent = model.get(prop_id)?;
    if !ent.type_name.eq_ignore_ascii_case("IFCPROPERTYSINGLEVALUE") {
        return None;
    }
    // IFCPROPERTYSINGLEVALUE(Name[0], Description[1], NominalValue[2], Unit[3])
    let args = parse_arg_list(ent.raw_args);
    let pname = args.first().and_then(|v| v.as_str())?;
    if pname.eq_ignore_ascii_case(target_name) {
        return args.get(2).cloned().filter(|v| !v.is_null());
    }
    None
}

fn read_physical_quantity<'a>(
    model: &'a StepModel<'a>,
    qid: EntityId,
    target_name: &str,
) -> Option<StepValue<'a>> {
    let ent = model.get(qid)?;
    let tname = ent.type_name.to_ascii_uppercase();
    // IFCQUANTITYLENGTH / AREA / VOLUME / COUNT / WEIGHT: (Name[0], Description[1], Unit[2], Value[3])
    if tname.starts_with("IFCQUANTITY") {
        let args = parse_arg_list(ent.raw_args);
        let qname = args.first().and_then(|v| v.as_str())?;
        if qname.eq_ignore_ascii_case(target_name) {
            return args.get(3).cloned().filter(|v| !v.is_null());
        }
    }
    None
}

fn extract_material_name(model: &StepModel<'_>, mat_id: EntityId) -> Option<String> {
    let ent = model.get(mat_id)?;
    let tname = ent.type_name.to_ascii_uppercase();
    let args = parse_arg_list(ent.raw_args);
    match tname.as_str() {
        "IFCMATERIAL" => args
            .first()
            .and_then(|v| v.as_str())
            .filter(|s| !s.is_empty())
            .map(|s| s.to_string()),
        "IFCMATERIALLAYERSETUSAGE" => {
            // ForLayerSet is attr 0
            let ls_id = args.first().and_then(|v| v.as_ref())?;
            extract_material_name(model, ls_id)
        }
        "IFCMATERIALLAYERSET" => {
            // MaterialLayers[0], LayerSetName[1]
            if let Some(layers) = args.first().and_then(|v| v.as_list()) {
                for l in layers {
                    if let Some(lid) = l.as_ref() {
                        // IFCMATERIALLAYER(Material[0], LayerThickness[1], ...)
                        if let Some(mid) = model.get_arg(lid, 0).and_then(|v| v.as_ref()) {
                            if let Some(n) = extract_material_name(model, mid) {
                                return Some(n);
                            }
                        }
                    }
                }
            }
            args.get(1)
                .and_then(|v| v.as_str())
                .filter(|s| !s.is_empty())
                .map(|s| s.to_string())
        }
        "IFCMATERIALCONSTITUENTSET" => {
            // Name[0], Description[1], MaterialConstituents[2]
            if let Some(n) = args.first().and_then(|v| v.as_str()).filter(|s| !s.is_empty()) {
                return Some(n.to_string());
            }
            if let Some(cs) = args.get(2).and_then(|v| v.as_list()) {
                for c in cs {
                    if let Some(cid) = c.as_ref() {
                        // IFCMATERIALCONSTITUENT(Name[0], Desc[1], Material[2], ...)
                        if let Some(mid) = model.get_arg(cid, 2).and_then(|v| v.as_ref()) {
                            if let Some(n) = extract_material_name(model, mid) {
                                return Some(n);
                            }
                        }
                    }
                }
            }
            None
        }
        "IFCMATERIALPROFILESETUSAGE" => {
            let ps_id = args.first().and_then(|v| v.as_ref())?;
            extract_material_name(model, ps_id)
        }
        "IFCMATERIALPROFILESET" => {
            // Name[0], Description[1], MaterialProfiles[2]
            if let Some(ps) = args.get(2).and_then(|v| v.as_list()) {
                for p in ps {
                    if let Some(pid) = p.as_ref() {
                        // IFCMATERIALPROFILE(Name[0], Desc[1], Material[2], ...)
                        if let Some(mid) = model.get_arg(pid, 2).and_then(|v| v.as_ref()) {
                            if let Some(n) = extract_material_name(model, mid) {
                                return Some(n);
                            }
                        }
                    }
                }
            }
            args.first()
                .and_then(|v| v.as_str())
                .filter(|s| !s.is_empty())
                .map(|s| s.to_string())
        }
        "IFCMATERIALLIST" => {
            if let Some(mats) = args.first().and_then(|v| v.as_list()) {
                for m in mats {
                    if let Some(mid) = m.as_ref() {
                        if let Some(n) = extract_material_name(model, mid) {
                            return Some(n);
                        }
                    }
                }
            }
            None
        }
        _ => None,
    }
}
