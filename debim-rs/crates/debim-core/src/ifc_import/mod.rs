pub mod csg_tess;
pub mod emitter;
pub mod geometry;
pub mod graph;
pub mod placement;
pub mod step_parser;

#[cfg(feature = "native")]
use std::path::Path;

pub use emitter::{ImportOptions, ImportResult, ImportStats};
pub use step_parser::StepError;

pub(crate) struct PerfTimer {
    #[cfg(not(target_arch = "wasm32"))]
    start: std::time::Instant,
}

impl PerfTimer {
    pub(crate) fn start() -> Self {
        Self {
            #[cfg(not(target_arch = "wasm32"))]
            start: std::time::Instant::now(),
        }
    }

    pub(crate) fn elapsed_ms(&self) -> f64 {
        #[cfg(not(target_arch = "wasm32"))]
        {
            self.start.elapsed().as_secs_f64() * 1000.0
        }
        #[cfg(target_arch = "wasm32")]
        {
            0.0
        }
    }
}

/// Import an IFC STEP string into a `.debim` YAML manifest using the Rust Fast-Path engine.
pub fn import_ifc_str(input: &str, options: &ImportOptions) -> Result<ImportResult, StepError> {
    let t_total = PerfTimer::start();

    let t_parse = PerfTimer::start();
    let model = step_parser::StepModel::parse(input)?;
    let parse_ms = t_parse.elapsed_ms();

    let t_graph = PerfTimer::start();
    let graph = graph::IfcGraph::build(&model);
    let graph_ms = t_graph.elapsed_ms();

    let (yaml, manifest, fallback_global_ids, geometry_ms, emit_ms, extracted_elements) =
        emitter::emit_manifest(&model, &graph, options);

    let fallback_elements = fallback_global_ids.len();
    let fast_path_elements = extracted_elements.saturating_sub(fallback_elements);
    let total_ms = t_total.elapsed_ms();

    let stats = ImportStats {
        schema: model.schema,
        length_scale: model.length_scale,
        total_step_entities: model.entity_count,
        extracted_elements,
        fast_path_elements,
        fallback_elements,
        parse_ms,
        graph_ms,
        geometry_ms,
        emit_ms,
        total_ms,
    };

    Ok(ImportResult {
        schema_version: crate::default_json_schema_version(),
        yaml,
        manifest,
        fallback_global_ids,
        stats,
    })
}

/// Import an IFC file from disk into a `.debim` YAML manifest using the Rust Fast-Path engine.
#[cfg(feature = "native")]
pub fn import_ifc_file(path: &Path, options: &ImportOptions) -> Result<ImportResult, StepError> {
    let bytes = std::fs::read(path)?;
    let content = String::from_utf8_lossy(&bytes);
    import_ifc_str(&content, options)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ast::ProjectManifest;

    const SAMPLE_IFC4_MM: &str = r#"ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');
FILE_NAME('sample.ifc','2026-01-01T00:00:00',(''),(''),'','','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('0001_PROJ',$,'Sample Tower',$,$,$,$,$,#2);
#2=IFCUNITASSIGNMENT((#3));
#3=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);
#4=IFCBUILDINGSTOREY('0002_ST1',$,'Level 1',$,$,#10,$,$,.ELEMENT.,3500.0);
#10=IFCLOCALPLACEMENT($,#11);
#11=IFCAXIS2PLACEMENT3D(#12,$,$);
#12=IFCCARTESIANPOINT((0.,0.,3500.));
#20=IFCLOCALPLACEMENT(#10,#21);
#21=IFCAXIS2PLACEMENT3D(#22,#23,#24);
#22=IFCCARTESIANPOINT((1000.,2000.,0.));
#23=IFCDIRECTION((0.,0.,1.));
#24=IFCDIRECTION((1.,0.,0.));
#30=IFCRECTANGLEPROFILEDEF(.AREA.,$,$,4000.,200.);
#31=IFCDIRECTION((0.,0.,1.));
#32=IFCEXTRUDEDAREASOLID(#30,$,#31,3000.);
#33=IFCSHAPEREPRESENTATION($,'Body','SweptSolid',(#32));
#34=IFCPRODUCTDEFINITIONSHAPE($,$,(#33));
#40=IFCWALLSTANDARDCASE('0003_WALL1',$,'W-01',$,$,#20,#34,$);
#41=IFCRELCONTAINEDINSPATIALSTRUCTURE('0004_REL',$,$,$,(#40,#50,#60,#70),#4);
#45=IFCOPENINGELEMENT('0005_OPEN1',$,'Opening-1',$,$,#20,$,$);
#46=IFCRELVOIDSELEMENT('0006_VOID1',$,$,$,#40,#45);
#50=IFCDOOR('0007_DOOR1',$,'D-01',$,$,#20,$,$,2100.,900.,$,.SINGLE_SWING_LEFT.,$);
#51=IFCRELFILLSELEMENT('0008_FILL1',$,$,$,#45,#50);
#60=IFCCURTAINWALL('0009_CW1',$,'CW-01',$,$,#20,$,$);
#61=IFCOPENINGELEMENT('0010_OPEN2',$,'Opening-CW',$,$,#20,$,$);
#62=IFCRELVOIDSELEMENT('0011_VOID2',$,$,$,#60,#61);
#70=IFCDOOR('0012_CWDOOR',$,'D-CW-01',$,$,#20,$,$,2200.,1000.,$,$,$);
#71=IFCRELFILLSELEMENT('0013_FILL2',$,$,$,#61,#70);
ENDSEC;
END-ISO-10303-21;
"#;

    #[test]
    fn test_step_parser_rejects_lfs_and_legacy_schema() {
        let lfs = "version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 12345\n";
        assert!(matches!(
            import_ifc_str(lfs, &ImportOptions::default()),
            Err(StepError::GitLfsPointer)
        ));

        let legacy = "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC2X_FINAL'));\nENDSEC;\nDATA;\nENDSEC;\n";
        assert!(matches!(
            import_ifc_str(legacy, &ImportOptions::default()),
            Err(StepError::UnsupportedSchema(_))
        ));

        let no_hdr = "NOT A STEP FILE";
        assert!(matches!(
            import_ifc_str(no_hdr, &ImportOptions::default()),
            Err(StepError::MissingHeader)
        ));
    }

    #[test]
    fn test_unit_scale_p4_curtainwall_rule_and_yaml_parity() {
        let res = import_ifc_str(SAMPLE_IFC4_MM, &ImportOptions::default()).unwrap();
        assert_eq!(res.stats.schema, "IFC4");
        assert!((res.stats.length_scale - 0.001).abs() < 1e-9);
        assert!(res.fallback_global_ids.is_empty());

        // Must deserialize cleanly into debim-core ProjectManifest!
        let manifest: ProjectManifest = serde_yaml::from_str(&res.yaml).unwrap();
        assert_eq!(manifest.project.name, "Sample Tower");
        assert_eq!(manifest.spatial_structure.storeys.len(), 1);
        assert!((manifest.spatial_structure.storeys[0].elevation - 3.5).abs() < 1e-6);

        // Wall should exist and contain D-01 as nested child
        let wall = manifest
            .elements
            .iter()
            .find(|e| e.class == "IfcWall")
            .expect("wall present");
        assert_eq!(wall.tag.as_deref(), Some("W-01"));
        assert!((wall.height.unwrap() - 3.0).abs() < 1e-3);
        assert!((wall.thickness.unwrap() - 0.2).abs() < 1e-3);
        assert_eq!(wall.children.len(), 1);
        assert_eq!(wall.children[0].tag.as_deref(), Some("D-01"));

        // P4 Rule: CurtainWall-hosted door D-CW-01 MUST NOT be swallowed; must appear as top-level IfcCustomElement
        let cw_door = manifest
            .elements
            .iter()
            .find(|e| e.tag.as_deref() == Some("D-CW-01"));
        assert!(cw_door.is_some(), "P4 rule violated: CurtainWall door was swallowed!");
    }

    #[test]
    fn test_direct_geometry_extractors_and_advanced_brep_fallback() {
        let ifc = r#"ISO-10303-21;
HEADER;
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('P1',$,'GeomTest',$,$,$,$,$,#2);
#2=IFCUNITASSIGNMENT((#3));
#3=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#10=IFCLOCALPLACEMENT($,#11);
#11=IFCAXIS2PLACEMENT3D(#12,$,$);
#12=IFCCARTESIANPOINT((5.,10.,0.));
#20=IFCCARTESIANPOINTLIST3D(((0.,0.,0.),(2.,0.,0.),(2.,3.,0.),(0.,3.,4.)));
#21=IFCTRIANGULATEDFACESET(#20,$,$,((1,2,3),(1,3,4)),$);
#22=IFCSHAPEREPRESENTATION($,'Body','Tessellation',(#21));
#23=IFCPRODUCTDEFINITIONSHAPE($,$,(#22));
#24=IFCBUILDINGELEMENTPROXY('GID_TFS',$,'MeshBox',$,$,#10,#23,$);
#30=IFCADVANCEDBREP(#31);
#31=IFCCLOSEDSHELL(());
#32=IFCSHAPEREPRESENTATION($,'Body','Brep',(#30));
#33=IFCPRODUCTDEFINITIONSHAPE($,$,(#32));
#34=IFCBUILDINGELEMENTPROXY('GID_NURBS',$,'NurbsThing',$,$,#10,#33,$);
#40=IFCCARTESIANPOINT((0.,0.,0.));
#41=IFCCARTESIANPOINT((0.,0.,5.));
#42=IFCPOLYLINE((#40,#41));
#43=IFCSWEPTDISKSOLID(#42,0.1,$,$,$);
#44=IFCSHAPEREPRESENTATION($,'Body','AdvancedSweptSolid',(#43));
#45=IFCPRODUCTDEFINITIONSHAPE($,$,(#44));
#46=IFCPIPESEGMENT('GID_PIPE',$,'Pipe-01',$,$,#10,#45,$,$);
ENDSEC;
END-ISO-10303-21;
"#;
        let res = import_ifc_str(ifc, &ImportOptions::default()).unwrap();
        assert_eq!(res.fallback_global_ids, vec!["GID_NURBS".to_string()]);
        let manifest: ProjectManifest = serde_yaml::from_str(&res.yaml).unwrap();
        let mesh_box = manifest
            .elements
            .iter()
            .find(|e| e.tag.as_deref() == Some("MeshBox"))
            .unwrap();
        let dims = mesh_box.dimensions.as_ref().unwrap();
        assert!((dims.width.unwrap() - 2.0).abs() < 1e-3);
        assert!((dims.depth.unwrap() - 3.0).abs() < 1e-3);
        assert!((dims.height.unwrap() - 4.0).abs() < 1e-3);

        let pipe = manifest
            .elements
            .iter()
            .find(|e| e.tag.as_deref() == Some("Pipe-01"))
            .unwrap();
        let pdims = pipe.dimensions.as_ref().unwrap();
        assert!((pdims.width.unwrap() - 0.2).abs() < 1e-3);
        assert!((pdims.height.unwrap() - 5.2).abs() < 1e-3);
    }

    #[test]
    fn test_real_ifc_fixture_if_present() {
        let fixture = Path::new("../../tests/fixtures/Building-Architecture.ifc");
        if fixture.exists() {
            let res = import_ifc_file(fixture, &ImportOptions::default()).unwrap();
            assert!(res.stats.extracted_elements > 10);
            let _manifest: ProjectManifest = serde_yaml::from_str(&res.yaml).unwrap();
        }
    }

    #[test]
    fn test_ifc43_civil_rail_road_chimney_and_unnamed_sanitary_roundtrip() {
        let ifc = r#"ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [ReferenceView]'),'2;1');
FILE_NAME('civil_infra.ifc','2026-01-01T00:00:00',(''),(''),'','','');
FILE_SCHEMA(('IFC4X3_ADD2'));
ENDSEC;
DATA;
#1=IFCPROJECT('P_CIVIL',$,'Civil & Sanitary Test',$,$,$,$,$,#2);
#2=IFCUNITASSIGNMENT((#3));
#3=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#10=IFCLOCALPLACEMENT($,#11);
#11=IFCAXIS2PLACEMENT3D(#12,$,$);
#12=IFCCARTESIANPOINT((10.,20.,0.));
#20=IFCRECTANGLEPROFILEDEF(.AREA.,$,$,2.0,1.0);
#21=IFCDIRECTION((0.,0.,1.));
#22=IFCEXTRUDEDAREASOLID(#20,$,#21,3.0);
#23=IFCSHAPEREPRESENTATION($,'Body','SweptSolid',(#22));
#24=IFCPRODUCTDEFINITIONSHAPE($,$,(#23));
#101=IFCSANITARYTERMINAL('2O2Fr$t4X7Zf8NOew3FLOH',$,$,$,$,#10,#24,$);
#102=IFCSANITARYTERMINAL('2O2Fr$t4X7Zf8NOew3FLOI',$,$,$,$,#10,#24,$);
#103=IFCTRACKELEMENT('GID_TRACK',$,'Track-01',$,$,#10,#24,$,$);
#104=IFCEARTHWORKSFILL('GID_FILL',$,'Fill-01',$,$,#10,#24,$);
#105=IFCEARTHWORKSCUT('GID_CUT',$,'Cut-01',$,$,#10,#24,$);
#106=IFCEARTHWORKSELEMENT('GID_EW',$,'Earthworks-01',$,$,#10,#24,$);
#107=IFCBRIDGE('GID_BRIDGE',$,'Bridge-01',$,$,#10,#24,$,$);
#108=IFCROAD('GID_ROAD',$,'Road-01',$,$,#10,#24,$,$);
#109=IFCALIGNMENT('GID_ALIGN',$,'Align-01',$,$,#10,#24,$);
#110=IFCRAILWAY('GID_RAIL',$,'Rail-01',$,$,#10,#24,$,$);
#111=IFCRAILWAYPART('GID_RAILP',$,'RailPart-01',$,$,#10,#24,$,$);
#112=IFCRETAININGWALL('GID_RETWALL',$,'RetWall-01',$,$,#10,#24,$,$);
#113=IFCCHIMNEY('GID_CHIM',$,'Chimney-01',$,$,#10,#24,$,$);
ENDSEC;
END-ISO-10303-21;
"#;
        let res = import_ifc_str(ifc, &ImportOptions::default()).unwrap();
        assert_eq!(res.stats.schema, "IFC4X3_ADD2");
        assert_eq!(res.stats.extracted_elements, 13);
        assert!(res.fallback_global_ids.is_empty());

        let manifest: ProjectManifest = serde_yaml::from_str(&res.yaml).unwrap();
        assert_eq!(manifest.elements.len(), 13);

        // Unnamed IFCSANITARYTERMINALs get deterministic unique SAN-<step_id> tags
        let san101 = manifest.elements.iter().find(|e| e.tag.as_deref() == Some("SAN-101"));
        let san102 = manifest.elements.iter().find(|e| e.tag.as_deref() == Some("SAN-102"));
        assert!(san101.is_some(), "Unnamed IFCSANITARYTERMINAL #101 missing");
        assert!(san102.is_some(), "Unnamed IFCSANITARYTERMINAL #102 missing");

        // All civil/infra/chimney elements must be present with extracted dimensions
        for expected_tag in &[
            "Track-01",
            "Fill-01",
            "Cut-01",
            "Earthworks-01",
            "Bridge-01",
            "Road-01",
            "Align-01",
            "Rail-01",
            "RailPart-01",
            "RetWall-01",
            "Chimney-01",
        ] {
            let elem = manifest
                .elements
                .iter()
                .find(|e| e.tag.as_deref() == Some(*expected_tag))
                .unwrap_or_else(|| panic!("Missing imported element {}", expected_tag));
            let dims = elem.dimensions.as_ref().expect("dimensions extracted");
            assert!((dims.width.unwrap() - 2.0).abs() < 1e-3);
            assert!((dims.depth.unwrap() - 1.0).abs() < 1e-3);
            assert!((dims.height.unwrap() - 3.0).abs() < 1e-3);
        }

        // Round-trip back to native IFC4 STEP
        let resolved = crate::spatial::resolve_manifest(&manifest);
        assert_eq!(resolved.proxies.len(), 13);
        let roundtrip_ifc = crate::step_writer::compile_to_native_ifc4(&resolved);
        assert!(roundtrip_ifc.contains("IFCCHIMNEY("));
        assert!(roundtrip_ifc.contains("IFCBUILDINGELEMENTPROXY("));
        assert!(roundtrip_ifc.contains("Track-01"));
        assert!(roundtrip_ifc.contains("SAN-101"));
    }

    #[test]
    fn test_unique_tag_dedup_and_assembly_containers_and_product_catchall() {
        let ifc = r#"ISO-10303-21;
HEADER;
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('P1',$,'DupAndAssemblyTest',$,$,$,$,$,#2);
#2=IFCUNITASSIGNMENT((#3));
#3=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#4=IFCSITE('S1',$,'Site',$,$,#10,$,$,.ELEMENT.,$,$,$,$,$);
#5=IFCBUILDING('B1',$,'Bldg',$,$,#10,$,$,.ELEMENT.,$,$,$);
#6=IFCBUILDINGSTOREY('ST1',$,'Level 1',$,$,#10,$,$,.ELEMENT.,0.0);
#7=IFCRELAGGREGATES('R1',$,$,$,#1,(#4));
#8=IFCRELAGGREGATES('R2',$,$,$,#4,(#5));
#9=IFCRELAGGREGATES('R3',$,$,$,#5,(#6));
#10=IFCLOCALPLACEMENT($,#11);
#11=IFCAXIS2PLACEMENT3D(#12,$,$);
#12=IFCCARTESIANPOINT((0.,0.,0.));
#13=IFCLOCALPLACEMENT(#10,#14);
#14=IFCAXIS2PLACEMENT3D(#15,$,$);
#15=IFCCARTESIANPOINT((2.,0.,0.));
#20=IFCRECTANGLEPROFILEDEF(.AREA.,$,$,0.1,0.1);
#21=IFCDIRECTION((0.,0.,1.));
#22=IFCEXTRUDEDAREASOLID(#20,$,#21,3.0);
#23=IFCSHAPEREPRESENTATION($,'Body','SweptSolid',(#22));
#24=IFCPRODUCTDEFINITIONSHAPE($,$,(#23));
#30=IFCCURTAINWALL('GID_CW',$,'CW-Facade',$,$,#10,$,$);
#31=IFCMEMBER('GID_MEM1AAAAAAAA',$,'Stud-A',$,$,#10,#24,$);
#32=IFCMEMBER('GID_MEM2BBBBBBBB',$,'Stud-A',$,$,#13,#24,$);
#33=IFCPLATE('GID_PLT1CCCCCCCC',$,'Glass-1',$,$,#10,#24,$);
#34=IFCRELAGGREGATES('R_CW',$,$,$,#30,(#31,#32,#33));
#35=IFCELEMENTASSEMBLY('GID_ASM',$,'Truss-1',$,$,#10,$,$,$,.TRUSS.);
#36=IFCFASTENER('GID_FST1DDDDDDDD',$,'Stud-A',$,$,#10,#24,$);
#37=IFCRELAGGREGATES('R_ASM',$,$,$,#35,(#36));
#38=IFCFACILITYPART('GID_FP1EEEEEEEEE',$,'RoadDeck-1',$,$,#10,#24,$,.LONGITUDINAL.);
#39=IFCRELCONTAINEDINSPATIALSTRUCTURE('R_ST',$,$,$,(#30,#35,#38),#6);
ENDSEC;
END-ISO-10303-21;
"#;
        let res = import_ifc_str(ifc, &ImportOptions::default()).unwrap();
        let manifest: ProjectManifest = serde_yaml::from_str(&res.yaml).unwrap();
        let tags: Vec<&str> = manifest
            .elements
            .iter()
            .filter_map(|e| e.tag.as_deref())
            .collect();

        // Empty assembly containers with IsDecomposedBy children must not emit phantom boxes
        assert!(!tags.contains(&"CW-Facade"));
        assert!(!tags.contains(&"Truss-1"));

        // Duplicate-named IfcMember + IfcFastener must all be emitted with deduplicated tags
        assert!(tags.contains(&"Stud-A"));
        assert!(tags.contains(&"Stud-A-GID_MEM2"));
        assert!(tags.contains(&"Stud-A-GID_FST1"));
        assert!(tags.contains(&"Glass-1"));

        // Remaining IfcProduct with Representation (IfcFacilityPart) must be emitted
        assert!(tags.contains(&"RoadDeck-1"));
        assert_eq!(manifest.elements.len(), 5);

        // Verify global_id is preserved in JSON manifest
        let elems_json = res.manifest["elements"].as_array().unwrap();
        let gids: Vec<&str> = elems_json
            .iter()
            .filter_map(|e| e["global_id"].as_str())
            .collect();
        assert!(gids.contains(&"GID_MEM1AAAAAAAA"));
        assert!(gids.contains(&"GID_MEM2BBBBBBBB"));
        assert!(gids.contains(&"GID_FST1DDDDDDDD"));
        assert!(gids.contains(&"GID_FP1EEEEEEEEE"));
    }
}
