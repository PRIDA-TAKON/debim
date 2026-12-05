"""
Lightweight IR-driven HTML/Three.js 3D Viewer for deBIM v2.0.0.

Consumes `debim ir` JSON directly (from the Rust micro-core) and generates a
standalone 1-click HTML 3D viewer with OrbitControls, storey filtering, QTO HUD,
and full Cartesian/Radial geometry visualization.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Union

PathLike = Union[str, Path]

_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>deBIM v2.0 3D Viewer — __PROJECT_NAME__</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; overflow: hidden; }
    #canvas-container { width: 100vw; height: 100vh; }
    #hud {
      position: fixed; top: 16px; left: 16px; width: 290px;
      background: rgba(15, 23, 42, 0.88); border: 1px solid #334155;
      border-radius: 10px; padding: 14px; backdrop-filter: blur(8px);
      box-shadow: 0 10px 30px rgba(0,0,0,0.4); z-index: 10;
    }
    #hud h1 { font-size: 15px; color: #38bdf8; margin-bottom: 4px; }
    #hud .sub { font-size: 12px; color: #94a3b8; margin-bottom: 10px; }
    .metric-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 10px; }
    .metric { background: #1e293b; border-radius: 6px; padding: 6px 8px; }
    .metric .label { font-size: 10px; color: #94a3b8; text-transform: uppercase; }
    .metric .val { font-size: 13px; font-weight: 700; color: #f8fafc; }
    .section-title { font-size: 11px; font-weight: 600; color: #cbd5e1; margin: 8px 0 4px; text-transform: uppercase; }
    .toggles { display: flex; flex-wrap: wrap; gap: 6px; }
    .toggles label { font-size: 12px; display: flex; align-items: center; gap: 4px; background: #1e293b; padding: 3px 8px; border-radius: 4px; cursor: pointer; }
    #inspector { margin-top: 10px; padding-top: 8px; border-top: 1px solid #334155; font-size: 12px; color: #cbd5e1; min-height: 36px; }
  </style>
</head>
<body>
  <div id="hud">
    <h1>deBIM v2.0 3D Viewer</h1>
    <div class="sub" id="proj-title">__PROJECT_NAME__</div>
    <div class="metric-grid" id="qto-metrics"></div>
    <div class="section-title">Layers</div>
    <div class="toggles" id="layer-toggles"></div>
    <div id="inspector">Click any element to inspect its tag &amp; dimensions.</div>
  </div>
  <div id="canvas-container"></div>

  <script type="importmap">
    {
      "imports": {
        "three": "https://cdn.jsdelivr.net/npm/three@0.165.0/build/three.module.js",
        "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.165.0/examples/jsm/"
      }
    }
  </script>
  <script type="module">
    import * as THREE from 'three';
    import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

    const IR = __IR_JSON__;
    const resolved = IR.resolved || IR;
    const qto = IR.qto || {};

    // Populate QTO metrics
    const metricsEl = document.getElementById('qto-metrics');
    const metrics = [
      ['Concrete', `${(qto.total_concrete_m3 || 0).toFixed(2)} m³`],
      ['Formwork', `${(qto.total_formwork_m2 || 0).toFixed(1)} m²`],
      ['Rebar', `${(qto.total_rebar_kg || 0).toFixed(0)} kg`],
      ['Slab Area', `${(qto.total_slab_area_m2 || 0).toFixed(1)} m²`],
    ];
    metrics.forEach(([k, v]) => {
      const div = document.createElement('div');
      div.className = 'metric';
      div.innerHTML = `<div class="label">${k}</div><div class="val">${v}</div>`;
      metricsEl.appendChild(div);
    });

    // Scene setup (Z-up BIM -> Three.js Y-up mapping: (x, y, z) -> (x, z, -y))
    const container = document.getElementById('canvas-container');
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0f172a);

    const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.1, 2000);
    camera.position.set(16, 14, 18);

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.setPixelRatio(window.devicePixelRatio);
    container.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;

    scene.add(new THREE.AmbientLight(0xffffff, 0.65));
    const dirLight = new THREE.DirectionalLight(0xffffff, 0.85);
    dirLight.position.set(25, 40, 20);
    scene.add(dirLight);
    scene.add(new THREE.GridHelper(60, 60, 0x334155, 0x1e293b));

    const groups = {
      Columns: new THREE.Group(),
      Beams: new THREE.Group(),
      Walls: new THREE.Group(),
      Slabs: new THREE.Group(),
      Roofs: new THREE.Group(),
      Spaces: new THREE.Group(),
    };
    Object.values(groups).forEach(g => scene.add(g));

    const matCol = new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.6 });
    const matBeam = new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.6 });
    const matWall = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.8 });
    const matSlab = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.7 });
    const matRoof = new THREE.MeshStandardMaterial({ color: 0x0ea5e9, roughness: 0.5, side: THREE.DoubleSide });
    const matSpace = new THREE.MeshStandardMaterial({ color: 0x22c55e, transparent: true, opacity: 0.22, depthWrite: false });

    const pickables = [];

    // Columns
    (resolved.columns || []).forEach(c => {
      const geo = new THREE.BoxGeometry(c.width, c.height, c.depth);
      const mesh = new THREE.Mesh(geo, matCol);
      mesh.position.set(c.x, c.z + c.height / 2, -c.y);
      mesh.rotation.y = THREE.MathUtils.degToRad(c.rotation_deg || 0);
      mesh.userData = { class: 'IfcColumn', tag: c.tag, info: `${c.width}x${c.depth}x${c.height}m (${c.storey})` };
      groups.Columns.add(mesh);
      pickables.push(mesh);
    });

    // Beams
    (resolved.beams || []).forEach(b => {
      const dx = b.end[0] - b.start[0];
      const dy = b.end[1] - b.start[1];
      const len = Math.hypot(dx, dy);
      if (len < 1e-4) return;
      const geo = new THREE.BoxGeometry(len, b.depth, b.width);
      const mesh = new THREE.Mesh(geo, matBeam);
      const mx = (b.start[0] + b.end[0]) / 2;
      const my = (b.start[1] + b.end[1]) / 2;
      mesh.position.set(mx, b.start[2] - b.depth / 2, -my);
      mesh.rotation.y = Math.atan2(dy, dx);
      mesh.userData = { class: 'IfcBeam', tag: b.tag, info: `${b.width}x${b.depth}m L=${len.toFixed(2)}m (${b.storey})` };
      groups.Beams.add(mesh);
      pickables.push(mesh);
    });

    // Walls
    (resolved.walls || []).forEach(w => {
      const dx = w.end[0] - w.start[0];
      const dy = w.end[1] - w.start[1];
      const len = Math.hypot(dx, dy);
      if (len < 1e-4) return;
      const geo = new THREE.BoxGeometry(len, w.height, w.thickness);
      const mesh = new THREE.Mesh(geo, matWall);
      const mx = (w.start[0] + w.end[0]) / 2;
      const my = (w.start[1] + w.end[1]) / 2;
      mesh.position.set(mx, w.start[2] + w.height / 2, -my);
      mesh.rotation.y = Math.atan2(dy, dx);
      mesh.userData = { class: 'IfcWall', tag: w.tag, info: `L=${len.toFixed(2)}m H=${w.height}m t=${w.thickness}m (${w.storey})` };
      groups.Walls.add(mesh);
      pickables.push(mesh);
    });

    function extrudePoly(boundary, elev, depth, material, userData, targetGroup) {
      if (!boundary || boundary.length < 3) return;
      const shape = new THREE.Shape();
      shape.moveTo(boundary[0][0], boundary[0][1]);
      for (let i = 1; i < boundary.length; i++) shape.lineTo(boundary[i][0], boundary[i][1]);
      shape.closePath();
      const geo = new THREE.ExtrudeGeometry(shape, { depth: depth, bevelEnabled: false });
      geo.rotateX(-Math.PI / 2);
      const mesh = new THREE.Mesh(geo, material);
      mesh.position.y = elev;
      mesh.userData = userData;
      targetGroup.add(mesh);
      pickables.push(mesh);
    }

    // Slabs
    (resolved.slabs || []).forEach(s => {
      extrudePoly(s.boundary, s.elevation - s.thickness, s.thickness, matSlab,
        { class: 'IfcSlab', tag: s.tag, info: `Area=${(s.area || 0).toFixed(2)}m² t=${s.thickness}m (${s.storey})` }, groups.Slabs);
    });

    // Roofs
    (resolved.roofs || []).forEach(r => {
      extrudePoly(r.boundary, r.elevation, 0.25, matRoof,
        { class: 'IfcRoof', tag: r.tag, info: `${r.roof_type} ${r.pitch_deg}° Area=${(r.actual_area || 0).toFixed(2)}m²` }, groups.Roofs);
    });

    // Spaces
    const storeyElev = {};
    (resolved.storeys || []).forEach(st => { storeyElev[st.id] = st.elevation || 0; });
    (resolved.spaces || []).forEach(sp => {
      extrudePoly(sp.boundary, storeyElev[sp.storey] || 0, sp.height, matSpace,
        { class: 'IfcSpace', tag: sp.tag, info: `${sp.name} Area=${(sp.area || 0).toFixed(2)}m² H=${sp.height}m` }, groups.Spaces);
    });

    // Layer toggles
    const togglesEl = document.getElementById('layer-toggles');
    Object.entries(groups).forEach(([name, grp]) => {
      const lbl = document.createElement('label');
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = true;
      cb.addEventListener('change', () => { grp.visible = cb.checked; });
      lbl.appendChild(cb);
      lbl.appendChild(document.createTextNode(name));
      togglesEl.appendChild(lbl);
    });

    // Auto-frame camera
    const box = new THREE.Box3().setFromObject(scene);
    if (!box.isEmpty()) {
      const center = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3()).length();
      controls.target.copy(center);
      camera.position.copy(center).add(new THREE.Vector3(size * 0.9, size * 0.7, size * 0.9));
      controls.update();
    }

    // Raycaster inspector
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    const inspector = document.getElementById('inspector');
    window.addEventListener('click', (e) => {
      if (e.target.closest('#hud')) return;
      pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
      pointer.y = -(e.clientY / window.innerHeight) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (hits.length > 0) {
        const d = hits[0].object.userData;
        inspector.innerHTML = `<strong>${d.class}</strong> <code>${d.tag}</code><br/>${d.info}`;
      }
    });

    window.addEventListener('resize', () => {
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    });

    function animate() {
      requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    }
    animate();
  </script>
</body>
</html>
"""


def render_ir_viewer_html(ir: Dict[str, Any]) -> str:
    """Render a standalone HTML/Three.js 3D viewer string directly from deBIM JSON IR."""
    project_name = str(ir.get("project_name") or ir.get("resolved", {}).get("project_name") or "deBIM Model")
    ir_json = json.dumps(ir, ensure_ascii=False)
    return (
        _HTML_TEMPLATE
        .replace("__PROJECT_NAME__", project_name)
        .replace("__IR_JSON__", ir_json)
    )


def export_ir_to_html(ir: Dict[str, Any], output_path: PathLike) -> Path:
    """Write standalone HTML/Three.js 3D viewer file from deBIM JSON IR."""
    html = render_ir_viewer_html(ir)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
