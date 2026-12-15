"""Tests for GitHub Issue #605:
Expand lowpoly_primitives.js coverage across all IFC4.3 classes & subtypes.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

from debim.resolver import resolve_manifest
from debim.schema import (
    Grids,
    IfcAirTerminal,
    IfcBearing,
    IfcBridgePart,
    IfcChimney,
    IfcDamper,
    IfcDiscreteAccessory,
    IfcDistributionChamberElement,
    IfcDuctSegment,
    IfcEnergyConversionDevice,
    IfcFlowController,
    IfcFlowMovingDevice,
    IfcFurniture,
    IfcImpactProtectionDevice,
    IfcKerb,
    IfcLightFixture,
    IfcMarineFacility,
    IfcMooringDevice,
    IfcNavigationElement,
    IfcPavement,
    IfcRoadPart,
    Material,
    ProjectInfo,
    ProjectManifest,
    SpatialStructure,
    Storey,
)
from debim.viewer import generate_viewer_html

REPO_ROOT = Path(__file__).resolve().parent.parent
LOWPOLY_JS_PATH = REPO_ROOT / "src" / "debim" / "templates" / "lowpoly_primitives.js"
VIEWER_3D_PATH = REPO_ROOT / "src" / "debim" / "templates" / "viewer_3d.html"
SCHEMA_PY_PATH = REPO_ROOT / "src" / "debim" / "schema.py"


def _run_node(script: str) -> dict:
    res = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res.returncode == 0, f"Node failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    return json.loads(res.stdout)


def _node_three_mock_preamble() -> str:
    return r"""
const fs = require('fs');
class Vector3 {
  constructor(x=0,y=0,z=0){ this.x=x; this.y=y; this.z=z; }
  set(x,y,z){ this.x=x; this.y=y; this.z=z; return this; }
  copy(v){ this.x=v.x; this.y=v.y; this.z=v.z; return this; }
  clone(){ return new Vector3(this.x, this.y, this.z); }
  subVectors(a,b){ this.x=a.x-b.x; this.y=a.y-b.y; this.z=a.z-b.z; return this; }
  addVectors(a,b){ this.x=a.x+b.x; this.y=a.y+b.y; this.z=a.z+b.z; return this; }
  multiplyScalar(s){ this.x*=s; this.y*=s; this.z*=s; return this; }
  length(){ return Math.hypot(this.x, this.y, this.z); }
  normalize(){ const l=this.length()||1; this.x/=l; this.y/=l; this.z/=l; return this; }
}
class Quaternion { setFromUnitVectors(){ return this; } }
class Euler { set(x,y,z,order){ this.x=x; this.y=y; this.z=z; this.order=order; return this; } }
class Object3D {
  constructor(){
    this.children=[];
    this.position=new Vector3();
    this.scale=new Vector3(1,1,1);
    this.rotation=new Euler();
    this.quaternion=new Quaternion();
  }
  add(c){ this.children.push(c); return this; }
  traverse(fn){ fn(this); this.children.forEach(c => c.traverse(fn)); }
}
class Group extends Object3D { constructor(){ super(); this.isGroup=true; } }
class Mesh extends Object3D { constructor(geom, mat){ super(); this.isMesh=true; this.geometry=geom; this.material=mat; } }
class LineSegments extends Object3D { constructor(geom, mat){ super(); this.isLineSegments=true; this.geometry=geom; this.material=mat; } }
class Geom {
  rotateX(){ return this; }
  rotateY(){ return this; }
  rotateZ(){ return this; }
  scale(){ return this; }
  center(){ return this; }
}
class BoxGeometry extends Geom { constructor(w,d,h){ super(); this.type='BoxGeometry'; this.params=[w,d,h]; } }
class CylinderGeometry extends Geom { constructor(rt,rb,h,s){ super(); this.type='CylinderGeometry'; this.params=[rt,rb,h,s]; } }
class SphereGeometry extends Geom { constructor(r,w,h){ super(); this.type='SphereGeometry'; this.params=[r,w,h]; } }
class ExtrudeGeometry extends Geom { constructor(s,o){ super(); this.type='ExtrudeGeometry'; this.shape=s; this.opts=o; } }
class EdgesGeometry extends Geom { constructor(g){ super(); this.type='EdgesGeometry'; } }
class Path { moveTo(){} lineTo(){} closePath(){} }
class Shape extends Path { constructor(){ super(); this.holes=[]; } }
class Color { constructor(c){ this.c=c; } }
class MeshStandardMaterial { constructor(o){ Object.assign(this, o||{}); } }
class LineBasicMaterial { constructor(o){ Object.assign(this, o||{}); } }
const THREE = {
  Vector3, Quaternion, Euler, Object3D, Group, Mesh, LineSegments,
  BoxGeometry, CylinderGeometry, SphereGeometry, ExtrudeGeometry, EdgesGeometry,
  Path, Shape, Color, MeshStandardMaterial, LineBasicMaterial
};
function countMeshes(root) {
  let n = 0;
  root.traverse(o => { if (o.isMesh) n++; });
  return n;
}
"""


def test_lowpoly_js_node_syntax_check():
    res = subprocess.run(
        ["node", "--check", str(LOWPOLY_JS_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr


def test_all_schema_ifc_classes_covered_and_mesh_builders_execute():
    schema_src = SCHEMA_PY_PATH.read_text(encoding="utf-8")
    schema_classes = sorted(set(re.findall(r"^class (Ifc[A-Za-z0-9_]+)\(", schema_src, re.MULTILINE)))
    assert len(schema_classes) >= 65

    # Core structural/architectural/logical classes handled directly by viewer.py/viewer_3d.html
    # or routed via createForClass
    script = _node_three_mock_preamble() + f"""
const code = fs.readFileSync({json.dumps(str(LOWPOLY_JS_PATH))}, 'utf8');
eval(code);

const factoryZ = createDebimLowPolyFactory(THREE, {{ upAxis: 'Z', showEdges: true }});
const factoryY = createDebimLowPolyFactory(THREE, {{ upAxis: 'Y', showEdges: false }});

const cases = [
  // Sanitary
  ['san_wc', () => factoryZ.createSanitary('WC', 0.45, 0.72, 0.68)],
  ['san_urinal', () => factoryZ.createSanitary('URINAL', 0.35, 0.35, 0.65)],
  ['san_bathtub', () => factoryZ.createSanitary('BATHTUB', 1.60, 0.75, 0.55)],
  ['san_grease_trap', () => factoryZ.createSanitary('GREASE_TRAP', 0.55, 0.40, 0.40)],
  ['san_roof_drain', () => factoryZ.createSanitary('ROOFDRAIN', 0.20, 0.20, 0.15)],
  ['san_kitchen_2b', () => factoryZ.createSanitary('2_BOWL_DRAINER', 1.20, 0.50, 0.25)],

  // Furniture (existing + new)
  ['furn_table', () => factoryZ.createFurniture('TABLE', 1.4, 0.8, 0.75)],
  ['furn_bed', () => factoryZ.createFurniture('BED', 2.0, 1.8, 0.9)],
  ['furn_sofa', () => factoryZ.createFurniture('SOFA', 2.1, 0.9, 0.8)],
  ['furn_fridge', () => factoryZ.createFurniture('FRIDGE', 0.7, 0.7, 1.75)],
  ['furn_chair_dining', () => factoryZ.createFurniture('CHAIR', 0.48, 0.50, 0.88)],
  ['furn_chair_office', () => factoryZ.createFurniture('OFFICE_CHAIR', 0.62, 0.62, 1.05)],
  ['furn_wardrobe', () => factoryZ.createFurniture('WARDROBE', 1.60, 0.60, 2.10)],
  ['furn_shelf', () => factoryZ.createFurniture('BOOKCASE', 1.00, 0.35, 1.80)],
  ['furn_counter', () => factoryZ.createFurniture('KITCHEN_COUNTER', 2.40, 0.65, 0.85)],
  ['furn_tv_stand', () => factoryZ.createFurniture('TV_STAND', 1.80, 0.45, 1.15)],
  ['furn_bench', () => factoryZ.createFurniture('BENCH', 1.40, 0.42, 0.45)],
  ['furn_stool', () => factoryZ.createFurniture('BAR_STOOL', 0.40, 0.40, 0.75)],

  // Architectural & hardware
  ['arch_chimney', () => factoryZ.createArchitectural('CHIMNEY', 0.6, 0.6, 2.2)],
  ['arch_anchorbolt', () => factoryZ.createArchitectural('ANCHORBOLT', 0.3, 0.3, 0.35)],
  ['arch_gusset', () => factoryZ.createArchitectural('GUSSET', 0.3, 0.2, 0.4)],
  ['arch_bracket', () => factoryZ.createArchitectural('BRACKET', 0.25, 0.15, 0.3)],
  ['arch_door_hw', () => factoryZ.createDoorHardware(0.9, 0.04, 2.1, {{ operation_type: 'SINGLE_SWING_LEFT' }})],
  ['arch_door_slide', () => factoryZ.createDoorHardware(2.0, 0.05, 2.1, {{ operation_type: 'SLIDING' }})],
  ['arch_win_hw', () => factoryZ.createWindowHardware(1.2, 0.15, 1.2, {{ operation_type: 'DOUBLE_PANEL' }})],

  // MEP & HVAC & Lighting
  ['mep_downlight', () => factoryZ.createMEP('DOWNLIGHT', 0.15, 0.15, 0.08)],
  ['mep_led_tube', () => factoryZ.createMEP('LED_TUBE', 1.20, 0.10, 0.06)],
  ['mep_pendant', () => factoryZ.createMEP('PENDANT', 0.35, 0.35, 0.80)],
  ['mep_sconce', () => factoryZ.createMEP('WALL_LAMP', 0.20, 0.25, 0.28)],
  ['mep_floodlight', () => factoryZ.createMEP('FLOODLIGHT', 0.30, 0.20, 0.25)],
  ['mep_emergency', () => factoryZ.createMEP('SECURITYLIGHTING', 0.30, 0.10, 0.24)],
  ['mep_diffuser', () => factoryZ.createMEP('DIFFUSER', 0.60, 0.60, 0.18)],
  ['mep_grille', () => factoryZ.createMEP('RETURN_GRILLE', 0.60, 0.40, 0.12)],
  ['mep_hood', () => factoryZ.createMEP('KITCHEN_HOOD', 0.90, 0.50, 0.60)],
  ['mep_damper', () => factoryZ.createMEP('FIRE_DAMPER', 0.45, 0.30, 0.35)],
  ['mep_valve_gate', () => factoryZ.createMEP('GATE_VALVE', 0.25, 0.16, 0.28)],
  ['mep_valve_ball', () => factoryZ.createMEP('BALL_VALVE', 0.22, 0.14, 0.20)],
  ['mep_fitting_tee', () => factoryZ.createMEP('TEE', 0.20, 0.20, 0.20)],
  ['mep_fitting_red', () => factoryZ.createMEP('REDUCER', 0.24, 0.18, 0.18)],
  ['mep_vav', () => factoryZ.createMEP('AIR_CONTROLLER', 0.70, 0.45, 0.35)],
  ['mep_inline_fan', () => factoryZ.createMEP('INLINE_FAN', 0.45, 0.32, 0.32)],
  ['mep_cassette', () => factoryZ.createMEP('AC_INDOOR_CASSETTE', 0.84, 0.84, 0.28)],
  ['mep_concealed', () => factoryZ.createMEP('AC_INDOOR_CONCEALED', 1.0, 0.55, 0.28)],
  ['mep_chiller', () => factoryZ.createMEP('CHILLER', 3.0, 1.4, 2.1)],
  ['mep_ahu', () => factoryZ.createMEP('AHU', 2.4, 1.2, 1.5)],
  ['mep_boiler', () => factoryZ.createMEP('BOILER', 1.5, 0.9, 1.2)],
  ['mep_ct', () => factoryZ.createMEP('COOLING_TOWER', 2.0, 2.0, 2.5)],
  ['mep_solar', () => factoryZ.createMEP('SOLAR', 1.8, 1.0, 0.6)],
  ['mep_xfmr', () => factoryZ.createMEP('TRANSFORMER', 1.4, 1.0, 1.5)],
  ['mep_port_src', () => factoryZ.createDistributionPort('SOURCE', 0.10)],
  ['mep_port_sink', () => factoryZ.createDistributionPort('SINK', 0.10)],
  ['mep_duct_run', () => factoryZ.createDuctRun([[0,0,2.8],[3,0,2.8],[3,2,2.8]], {{ width: 0.4, height: 0.25 }})],
  ['mep_cable_tray', () => factoryZ.createCableCarrierRun([[0,0,2.7],[4,0,2.7],[4,3,2.7]], {{ diameter: 0.25, system_type: 'POWER' }})],
  ['mep_conduit', () => factoryZ.createCableCarrierRun([[0,0,1.2],[0,0,2.7],[2,0,2.7]], {{ diameter: 0.032, system_type: 'LIGHTING' }})],

  // IFC4.3 Civil Infrastructure
  ['civ_road_run', () => factoryZ.createRoadRun([[0,0,0],[20,0,0],[35,10,0]], {{ road_width: 7.0 }})],
  ['civ_kerb_run', () => factoryZ.createKerbRun([[0,0,0],[15,0,0]], {{ width: 0.15, height: 0.30 }})],
  ['civ_rail_run', () => factoryZ.createRailwayTrack([[0,0,0],[25,0,0]], {{ track_gauge: 1.435 }})],
  ['civ_guardrail_run', () => factoryZ.createGuardrailRun([[0,0,0],[12,0,0]], {{ width: 0.20, height: 0.80 }})],
  ['civ_align_run', () => factoryZ.createAlignmentRun([[0,0,0],[40,0,0]], {{ predefined_type: 'CANT' }})],
  ['civ_bearing_elast', () => factoryZ.createCivil('ELASTOMERIC', 0.6, 0.6, 0.25)],
  ['civ_bearing_pot', () => factoryZ.createCivil('POT', 0.6, 0.6, 0.25)],
  ['civ_bearing_roller', () => factoryZ.createCivil('ROLLER', 0.6, 0.6, 0.25)],
  ['civ_bollard', () => factoryZ.createCivil('BOLLARD', 0.6, 0.6, 0.6, {{ anchor_bolts_count: 4 }})],
  ['civ_cleat', () => factoryZ.createCivil('CLEAT', 0.5, 0.3, 0.35)],
  ['civ_fender', () => factoryZ.createCivil('ARCH_FENDER', 1.5, 0.64, 0.8, {{ frontal_panel: true }})],
  ['civ_buoy', () => factoryZ.createCivil('BUOY', 2.0, 2.0, 5.0, {{ light_color: 'GREEN' }})],
  ['civ_culvert', () => factoryZ.createCivil('CULVERT', 10.0, 4.5, 2.5, {{ cell_count: 2 }})],
  ['civ_crash_cushion', () => factoryZ.createCivil('CRASHCUSHION', 3.5, 0.8, 0.85)],
  ['civ_sleeper', () => factoryZ.createCivil('SLEEPER', 2.4, 0.28, 0.22)],
  ['civ_bridge_deck', () => factoryZ.createCivil('SUPERSTRUCTURE', 20.0, 10.0, 2.0)],
  ['civ_bridge_pier', () => factoryZ.createCivil('PIER', 4.0, 2.0, 6.0)],
  ['civ_bridge_abut', () => factoryZ.createCivil('ABUTMENT', 10.0, 2.5, 5.0)],
  ['civ_breakwater', () => factoryZ.createCivil('BREAKWATER', 30.0, 18.0, 8.0)],
  ['civ_seawall', () => factoryZ.createCivil('SEAWALL', 30.0, 5.0, 6.0)],
  ['civ_lock', () => factoryZ.createCivil('LOCK', 60.0, 20.0, 10.0)],
  ['civ_quay', () => factoryZ.createCivil('QUAY', 30.0, 12.0, 2.0)],
  ['civ_retaining', () => factoryZ.createCivil('RETAINING_WALL', 10.0, 2.5, 4.0)],
  ['civ_gabion', () => factoryZ.createCivil('GABION', 6.0, 1.5, 2.0)],
  ['civ_soil_nail', () => factoryZ.createCivil('SOIL_NAILING', 8.0, 0.4, 5.0)],
  ['civ_cut', () => factoryZ.createCivil('EARTHWORKS_CUT', 10.0, 8.0, 3.0)],
  ['civ_fill', () => factoryZ.createCivil('EARTHWORKS_FILL', 10.0, 8.0, 3.0)],
  ['civ_stratum', () => factoryZ.createCivil('GEOTECHNICAL_STRATUM', 12.0, 12.0, 4.0)],
  ['civ_pavement', () => factoryZ.createCivil('PAVEMENT_RIGID', 10.0, 7.0, 0.25)],
  ['civ_sidewalk', () => factoryZ.createCivil('SIDEWALK', 10.0, 2.0, 0.20)],
];

const results = {{}};
for (const [name, fn] of cases) {{
  const grp = fn();
  const cnt = countMeshes(grp);
  if (cnt < 2) {{
    throw new Error(`Builder ${{name}} produced too few meshes: ${{cnt}}`);
  }}
  results[name] = cnt;
}}

// Check every Ifc* class in schema.py via createForClass + Y-up wrapping
const schemaClasses = {json.dumps(schema_classes)};
const classCounts = {{}};
for (const cls of schemaClasses) {{
  const gZ = factoryZ.createForClass(cls, cls, 1.2, 0.8, 0.9, {{ points: [[0,0,0],[4,0,0]] }});
  const gY = factoryY.createForClass(cls, cls, 1.2, 0.8, 0.9, {{ points: [[0,0,0],[4,0,0]] }});
  const cz = countMeshes(gZ);
  const cy = countMeshes(gY);
  if (cz < 1 || cy < 1 || cz !== cy) {{
    throw new Error(`Class ${{cls}} invalid mesh count Z=${{cz}} Y=${{cy}}`);
  }}
  if (gY.children.length > 0 && Math.abs(gY.children[0].rotation.x + Math.PI / 2) > 1e-6) {{
    throw new Error(`Class ${{cls}} did not apply Y-up wrap`);
  }}
  classCounts[cls] = cz;
}}
console.log(JSON.stringify({{ builder_count: Object.keys(results).length, class_count: Object.keys(classCounts).length, results, classCounts }}));
"""
    out = _run_node(script)
    assert out["builder_count"] >= 75
    assert out["class_count"] == len(schema_classes)


def test_viewer_3d_html_script_syntax_valid():
    tpl = VIEWER_3D_PATH.read_text(encoding="utf-8")
    lowpoly_js = LOWPOLY_JS_PATH.read_text(encoding="utf-8")
    rendered = (
        tpl.replace("__PROJECT_NAME__", "TestProject")
        .replace("__LOWPOLY_PRIMITIVES_JS__", lowpoly_js)
        .replace("__IR_JSON__", json.dumps({"resolved": {}, "qto": {}}))
    )
    m = re.search(r'<script type="module">\n(.*?)\n  </script>', rendered, re.DOTALL)
    assert m is not None
    js_body = m.group(1)
    # Strip ES module imports to syntax-check the full viewer_3d.html script in Node
    js_no_import = re.sub(r"^\s*import\s+.*?;", "", js_body, flags=re.MULTILINE)
    res = subprocess.run(
        ["node", "--check", "-"],
        input=js_no_import,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res.returncode == 0, f"viewer_3d.html JS syntax error:\n{res.stderr}"
    assert "createForClass" in rendered
    assert "createDoorHardware" in rendered
    assert "createWindowHardware" in rendered


def test_viewer_py_emits_and_renders_all_new_ifc_classes():
    manifest = ProjectManifest(
        schema="IFC4.3",
        project=ProjectInfo(id="PRJ-605", name="Issue 605 Full Coverage Test"),
        spatial_structure=SpatialStructure(
            storeys=[Storey(id="L1", name="Level 1", elevation=0.0, height=3.5)],
            marine_facilities=[IfcMarineFacility(tag="PORT-01", predefined_type="PORT")],
        ),
        grids=Grids(axes_x={"1": 0.0, "2": 10.0}, axes_y={"A": 0.0, "B": 8.0}),
        materials=[Material(id="MAT_GEN", name="Generic", category="concrete")],
        elements=[
            IfcChimney(tag="CHIM-01", dimensions={"width": 0.6, "depth": 0.6, "height": 2.4}, placement={"storey": "L1", "grid": ["1", "A"]}),
            IfcDiscreteAccessory(tag="ACC-01", predefined_type="ANCHORBOLT", placement={"storey": "L1", "grid": ["1", "A"]}),
            IfcFurniture(tag="WARD-01", name="Wardrobe", predefined_type="WARDROBE", dimensions={"width": 1.6, "depth": 0.6, "height": 2.1}, placement={"storey": "L1", "grid": ["1", "A"]}),
            IfcLightFixture(tag="LGT-01", fixture_type="DOWNLIGHT", placement={"storey": "L1", "grid": ["1", "A"], "offset_z": 2.8}),
            IfcAirTerminal(tag="AT-01", terminal_type="DIFFUSER", placement={"storey": "L1", "grid": ["1", "A"], "offset_z": 2.8}),
            IfcDamper(tag="DMP-01", damper_type="FIRE_DAMPER", placement={"storey": "L1", "grid": ["1", "A"], "offset_z": 2.8}),
            IfcFlowController(tag="VAV-01", controller_type="AIR_CONTROLLER", placement={"storey": "L1", "grid": ["1", "A"], "offset_z": 2.8}),
            IfcEnergyConversionDevice(tag="CHIL-01", predefined_type="CHILLER", dimensions={"width": 2.5, "depth": 1.2, "height": 1.8}, placement={"storey": "L1", "grid": ["2", "A"]}),
            IfcFlowMovingDevice(tag="FAN-01", predefined_type="INLINE_FAN", dimensions={"width": 0.5, "depth": 0.35, "height": 0.35}, placement={"storey": "L1", "grid": ["2", "A"], "offset_z": 2.8}),
            IfcDuctSegment(tag="DUCT-01", system_type="SUPPLY_AIR", placement={"storey": "L1", "from_grid": ["1", "A"], "to_grid": ["2", "A"], "offset_z": 2.8}),
            IfcPavement(tag="PAV-01", predefined_type="RIGID", placement={"storey": "L1", "from_grid": ["1", "B"], "to_grid": ["2", "B"]}),
            IfcKerb(tag="KERB-01", placement={"storey": "L1", "from_grid": ["1", "B"], "to_grid": ["2", "B"]}),
            IfcImpactProtectionDevice(tag="GRD-01", name="W-Beam Guardrail", predefined_type="USERDEFINED", placement={"storey": "L1", "from_grid": ["1", "B"], "to_grid": ["2", "B"]}),
            IfcRoadPart(tag="RP-01", predefined_type="SIDEWALK", placement={"storey": "L1", "offset_x": 1.0, "offset_y": 1.0}),
            IfcDistributionChamberElement(tag="MH-01", predefined_type="MANHOLE", placement={"storey": "L1", "grid": ["2", "B"]}),
            IfcBridgePart(tag="BP-01", predefined_type="PIER", placement={"storey": "L1", "grid": ["1", "B"]}),
            IfcBearing(tag="BR-01", predefined_type="POT", placement={"storey": "L1", "grid": ["1", "B"]}),
            IfcMooringDevice(tag="BOL-01", predefined_type="BOLLARD", placement={"storey": "L1", "position": [2.0, 2.0, 0.0]}),
            IfcNavigationElement(tag="BUOY-01", predefined_type="BUOY", light_color="RED", placement={"storey": "L1", "position": [5.0, 5.0, 0.0]}),
        ],
    )
    resolved = resolve_manifest(manifest)
    html = generate_viewer_html(resolved)
    for expected_tag in [
        "CHIM-01", "ACC-01", "WARD-01", "LGT-01", "AT-01", "DMP-01", "VAV-01",
        "CHIL-01", "FAN-01", "DUCT-01", "PAV-01", "KERB-01", "GRD-01", "RP-01",
        "MH-01", "BP-01", "BR-01", "BOL-01", "BUOY-01", "PORT-01",
    ]:
        assert expected_tag in html, f"Missing tag {expected_tag} in viewer HTML"
    assert "createForClass" in html
    assert "createDuctRun" in html
    assert "createKerbRun" in html
    assert "createGuardrailRun" in html
    assert "createDistributionPort" in html
    assert "createDoorHardware" in html
    assert "createWindowHardware" in html

    # Verify the generated viewer.py inline <script> passes node --check
    scripts = re.findall(r"<script(?:\s+[^>]*)?>(.*?)</script>", html, re.DOTALL)
    main_script = max(scripts, key=len)
    res = subprocess.run(
        ["node", "--check", "-"],
        input=main_script,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert res.returncode == 0, f"viewer.py generated JS syntax error:\n{res.stderr}"
