// Shared Low-Poly Procedural Primitives for deBIM 3D Viewers
// Single source of truth used by both Python (viewer.py, Z-up) and Rust (viewer_3d.html, Y-up).
// All internal geometry is authored in BIM Z-up (X=width, Y=depth, Z=height).
// Pass { upAxis: 'Y' } to automatically orient for Three.js Y-up scenes: (x, y, z) -> (x, z, -y).

(function (global) {
  function createDebimLowPolyFactory(THREE, opts) {
    const options = opts || {};
    const upAxis = (options.upAxis || 'Z').toUpperCase();
    const showEdges = options.showEdges !== false;

    const unitBox = new THREE.BoxGeometry(1, 1, 1);

    // Shared PBR Material Palette
    const matCeramic = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.25, metalness: 0.05 });
    const matChrome = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.2, metalness: 0.75 });
    const matStainless = new THREE.MeshStandardMaterial({ color: 0xd1d5db, roughness: 0.28, metalness: 0.85 });
    const matFurnWood = new THREE.MeshStandardMaterial({ color: 0xa16207, roughness: 0.7 });
    const matWoodLight = new THREE.MeshStandardMaterial({ color: 0xd4a373, roughness: 0.65 });
    const matFabric = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.85, metalness: 0.02 });
    const matBedding = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.8, metalness: 0.02 });
    const matDarkMetal = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.45, metalness: 0.6 });
    const matPlasticWhite = new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.35, metalness: 0.05 });
    const matTankBlue = new THREE.MeshStandardMaterial({ color: 0x0284c7, roughness: 0.45, metalness: 0.1 });
    const matPanelGray = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.4, metalness: 0.4 });
    const matConcrete = new THREE.MeshStandardMaterial({ color: 0x9ca3af, roughness: 0.85, metalness: 0.05 });
    const matConcreteDark = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.85, metalness: 0.08 });
    const matAsphalt = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.9, metalness: 0.02 });
    const matSteel = new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.4, metalness: 0.65 });
    const matBrass = new THREE.MeshStandardMaterial({ color: 0xb45309, roughness: 0.35, metalness: 0.75 });
    const matCopper = new THREE.MeshStandardMaterial({ color: 0xd97706, roughness: 0.35, metalness: 0.7 });
    const matRubber = new THREE.MeshStandardMaterial({ color: 0x111827, roughness: 0.85, metalness: 0.05 });
    const matSafetyYellow = new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.45, metalness: 0.15 });
    const matSafetyRed = new THREE.MeshStandardMaterial({ color: 0xdc2626, roughness: 0.45, metalness: 0.15 });
    const matSafetyGreen = new THREE.MeshStandardMaterial({ color: 0x10b981, roughness: 0.45, metalness: 0.15 });
    const matWarmGlow = new THREE.MeshStandardMaterial({
      color: 0xfef08a, emissive: 0xfde047, emissiveIntensity: 0.35, roughness: 0.2
    });
    const matBrick = new THREE.MeshStandardMaterial({ color: 0x9a3412, roughness: 0.85, metalness: 0.02 });
    const matSoil = new THREE.MeshStandardMaterial({ color: 0x78350f, roughness: 0.92, metalness: 0.02 });
    const matSoilMid = new THREE.MeshStandardMaterial({ color: 0x92400e, roughness: 0.9, metalness: 0.02 });
    const matSoilTop = new THREE.MeshStandardMaterial({ color: 0xa16207, roughness: 0.88, metalness: 0.02 });
    const matBallast = new THREE.MeshStandardMaterial({ color: 0x57534e, roughness: 0.95, metalness: 0.02 });
    const matGlass = new THREE.MeshStandardMaterial({
      color: 0x38bdf8, transparent: true, opacity: 0.45, roughness: 0.15, metalness: 0.1
    });
    const matWhiteLine = new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.7, metalness: 0.02 });
    const matEdge = new THREE.LineBasicMaterial({ color: 0x475569, transparent: true, opacity: 0.45 });

    function addPart(parent, geom, mat, px, py, pz, sx, sy, sz) {
      const m = new THREE.Mesh(geom, mat);
      if (sx !== undefined) m.scale.set(sx, sy, sz);
      m.position.set(px || 0, py || 0, pz || 0);
      if (showEdges) {
        m.add(new THREE.LineSegments(new THREE.EdgesGeometry(geom), matEdge));
      }
      parent.add(m);
      return m;
    }

    function addRotPart(parent, geom, mat, px, py, pz, rx, ry, rz, sx, sy, sz) {
      const m = addPart(parent, geom, mat, px, py, pz, sx, sy, sz);
      m.rotation.set(rx || 0, ry || 0, rz || 0);
      return m;
    }

    function cylZ(rTop, rBot, len, segs) {
      const g = new THREE.CylinderGeometry(rTop, rBot, len, segs || 8);
      g.rotateX(Math.PI / 2);
      return g;
    }

    function cylX(rTop, rBot, len, segs) {
      const g = new THREE.CylinderGeometry(rTop, rBot, len, segs || 8);
      g.rotateZ(Math.PI / 2);
      return g;
    }

    function cylY(rTop, rBot, len, segs) {
      return new THREE.CylinderGeometry(rTop, rBot, len, segs || 8);
    }

    function addFourLegs(g, w, d, legH, legW, zBot, inset, mat) {
      const ox = Math.max(0.02, w * 0.5 - legW * 0.5 - (inset || 0));
      const oy = Math.max(0.02, d * 0.5 - legW * 0.5 - (inset || 0));
      [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (pair) {
        addPart(g, unitBox, mat, pair[0] * ox, pair[1] * oy, zBot + legH * 0.5, legW, legW, legH);
      });
    }

    function makeTrapezoidX(len, wBot, wTop, h) {
      const s = new THREE.Shape();
      s.moveTo(-wBot * 0.5, -h * 0.5);
      s.lineTo(wBot * 0.5, -h * 0.5);
      s.lineTo(wTop * 0.5, h * 0.5);
      s.lineTo(-wTop * 0.5, h * 0.5);
      s.closePath();
      const geom = new THREE.ExtrudeGeometry(s, { depth: len, bevelEnabled: false });
      geom.center();
      geom.rotateY(Math.PI / 2);
      geom.rotateX(Math.PI / 2);
      return geom;
    }

    function orientSegmentGroup(p0, p1) {
      const dir = new THREE.Vector3().subVectors(p1, p0);
      const len = dir.length();
      if (len < 1e-4) return null;
      const segGrp = new THREE.Group();
      segGrp.position.addVectors(p0, p1).multiplyScalar(0.5);
      const yaw = Math.atan2(dir.y, dir.x);
      const horizLen = Math.hypot(dir.x, dir.y);
      const pitch = Math.atan2(dir.z, horizLen);
      segGrp.rotation.set(0, -pitch, yaw, 'ZYX');
      return { segGrp: segGrp, len: len, dir: dir };
    }

    function forEachSegment(points, cb) {
      const pts = points || [];
      for (let i = 0; i < pts.length - 1; i++) {
        const p0 = new THREE.Vector3(pts[i][0], pts[i][1], pts[i][2]);
        const p1 = new THREE.Vector3(pts[i + 1][0], pts[i + 1][1], pts[i + 1][2]);
        const info = orientSegmentGroup(p0, p1);
        if (!info) continue;
        cb(info.segGrp, info.len, p0, p1, i, pts.length - 1);
      }
    }

    function wrapUpAxis(innerGroup) {
      if (upAxis === 'Y') {
        const wrapper = new THREE.Group();
        innerGroup.rotation.x = -Math.PI / 2;
        wrapper.add(innerGroup);
        return wrapper;
      }
      return innerGroup;
    }

    function resolveSubtypeText(subtype, extra) {
      const ex = extra || {};
      return [
        subtype,
        ex.predefined_type,
        ex.fixture_type,
        ex.equipment_type,
        ex.terminal_type,
        ex.damper_type,
        ex.controller_type,
        ex.fender_type,
        ex.bollard_type,
        ex.furniture_type,
        ex.outlet_type,
        ex.board_type,
        ex.fan_type,
        ex.tank_type,
        ex.name,
        ex.tag,
        ex.fixture_name_th,
      ].filter(Boolean).join(' ').toUpperCase();
    }

    // -------------------------------------------------------------------------
    // 1. Sanitary & Waste Terminals (IfcSanitaryTerminal, IfcWasteTerminal)
    // -------------------------------------------------------------------------
    function createSanitary(subtype, w, d, h, extra) {
      w = w || 0.5;
      d = d || 0.5;
      h = h || 0.5;
      const optsExtra = extra || {};
      const ft = resolveSubtypeText(subtype, optsExtra);
      const g = new THREE.Group();

      if (ft.includes('WATER') || ft.includes('CLOSET') || ft.includes('WC') || ft.includes('TOILET') || ft.includes('ชักโครก')) {
        const seatH = h * 0.578;
        const rearX = -w * 0.50;
        const frontX = w * 0.50;
        const midX = -w * 0.12;
        const halfD = d * 0.50;

        const uShape = new THREE.Shape();
        uShape.moveTo(midX, -halfD * 0.96);
        uShape.lineTo(w * 0.18, -halfD * 0.92);
        uShape.lineTo(w * 0.38, -halfD * 0.72);
        uShape.lineTo(frontX, -halfD * 0.35);
        uShape.lineTo(frontX, halfD * 0.35);
        uShape.lineTo(w * 0.38, halfD * 0.72);
        uShape.lineTo(w * 0.18, halfD * 0.92);
        uShape.lineTo(midX, halfD * 0.96);
        uShape.closePath();

        const bowlGeom = new THREE.ExtrudeGeometry(uShape, { depth: seatH, bevelEnabled: false });
        addPart(g, bowlGeom, matCeramic, 0, 0, -h * 0.50);

        const lidGeom = new THREE.ExtrudeGeometry(uShape, { depth: Math.max(0.025, h * 0.045), bevelEnabled: false });
        lidGeom.scale(0.95, 0.92, 1.0);
        addPart(g, lidGeom, matCeramic, w * 0.01, 0, -h * 0.50 + seatH);

        const tankW = w * 0.36;
        const tankH = h * 0.96;
        addPart(g, unitBox, matCeramic, rearX + tankW * 0.5, 0, -h * 0.50 + tankH * 0.5, tankW, d, tankH);
        addPart(g, unitBox, matCeramic, rearX + tankW * 0.5, 0, h * 0.48, tankW * 1.02, d * 1.02, h * 0.04);
        addPart(g, unitBox, matChrome, rearX + tankW * 0.5, 0, h * 0.505, 0.045, 0.045, 0.015);
        addPart(g, unitBox, matChrome, rearX + tankW * 0.45, -d * 0.505, h * 0.38, 0.025, 0.015, 0.025);
      } else if (ft.includes('URINAL') || ft.includes('โถปัสสาวะ')) {
        // Wall-hung ceramic urinal with side privacy shroud, recessed basin & top chrome flushometer
        addPart(g, unitBox, matCeramic, -w * 0.38, 0, 0, w * 0.22, d * 0.92, h * 0.88);
        addPart(g, unitBox, matCeramic, -w * 0.05, -d * 0.42, -h * 0.06, w * 0.72, d * 0.12, h * 0.72);
        addPart(g, unitBox, matCeramic, -w * 0.05, d * 0.42, -h * 0.06, w * 0.72, d * 0.12, h * 0.72);
        addPart(g, unitBox, matCeramic, 0, 0, -h * 0.36, w * 0.82, d * 0.92, h * 0.16);
        addPart(g, cylZ(0.028, 0.028, 0.01, 10), matChrome, 0, 0, -h * 0.28);
        addPart(g, cylZ(0.014, 0.014, h * 0.20, 8), matChrome, -w * 0.22, 0, h * 0.42);
        addPart(g, unitBox, matChrome, -w * 0.16, 0, h * 0.48, 0.07, 0.05, 0.05);
      } else if (ft.includes('BATHTUB') || ft.includes('BATH_TUB') || ft.includes('TUB') || /\bBATH\b/.test(ft) || ft.includes('อ่างอาบน้ำ')) {
        // Skirted Bathtub: hollow rim, sloped back rest, chrome deck mixer & drain
        const rimH = Math.max(0.04, h * 0.12);
        const wallT = Math.min(0.08, Math.min(w, d) * 0.12);
        addPart(g, unitBox, matCeramic, 0, 0, -h * 0.5 + rimH * 0.6, w * 0.96, d * 0.96, rimH * 1.2);
        addPart(g, unitBox, matCeramic, -w * 0.5 + wallT * 0.5, 0, 0, wallT, d, h);
        addPart(g, unitBox, matCeramic, w * 0.5 - wallT * 0.5, 0, 0, wallT, d, h);
        addPart(g, unitBox, matCeramic, 0, -d * 0.5 + wallT * 0.5, 0, w, wallT, h);
        addPart(g, unitBox, matCeramic, 0, d * 0.5 - wallT * 0.5, 0, w, wallT, h);
        addPart(g, cylZ(0.028, 0.028, 0.012, 10), matChrome, w * 0.28, 0, -h * 0.5 + rimH * 1.2 + 0.005);
        addPart(g, cylZ(0.016, 0.018, 0.10, 8), matChrome, w * 0.44, 0, h * 0.5 + 0.05);
        addPart(g, unitBox, matChrome, w * 0.36, 0, h * 0.5 + 0.09, 0.14, 0.03, 0.025);
      } else if (ft.includes('KITCHEN') || ft.includes('DISH') || ft.includes('COUNTER_SINK') || ft.includes('BOWL') || ft.includes('DRAINER') || ft.includes('ล้างจาน')) {
        const bowls = Number(optsExtra.bowls) === 2 || /2_?BOWL|DOUBLE|2หลุม|สองหลุม/.test(ft) ? 2 : 1;
        const hasDrainer = Boolean(optsExtra.drainer) || /DRAINER|TRAY|1_?DRAIN|ถาด/.test(ft);
        const drainerLeft = String(optsExtra.drainer_side || '').toUpperCase() === 'LEFT' || /DRAINER_LEFT|ถาดซ้าย/.test(ft);

        const rimT = Math.max(0.015, h * 0.06);
        const bowlH = h * 0.62;
        const rimW = Math.min(0.055, w * 0.06);
        const rimD = Math.min(0.055, d * 0.10);
        const divW = Math.min(0.04, w * 0.04);

        const outer = new THREE.Shape();
        outer.moveTo(-w * 0.5, -d * 0.5);
        outer.lineTo(w * 0.5, -d * 0.5);
        outer.lineTo(w * 0.5, d * 0.5);
        outer.lineTo(-w * 0.5, d * 0.5);
        outer.closePath();

        const hy0 = -d * 0.5 + rimD;
        const hy1 = d * 0.5 - rimD * 1.6;
        const bd = hy1 - hy0;
        const bcy = (hy0 + hy1) * 0.5;

        const usableX0 = -w * 0.5 + rimW;
        const usableX1 = w * 0.5 - rimW;
        const usableW = usableX1 - usableX0;
        const drainerW = hasDrainer ? usableW * (bowls === 2 ? 0.32 : 0.42) : 0;
        const bowlsX0 = drainerLeft ? usableX0 + drainerW + (hasDrainer ? divW : 0) : usableX0;
        const bowlsX1 = drainerLeft ? usableX1 : usableX1 - drainerW - (hasDrainer ? divW : 0);
        const bowlsTotalW = bowlsX1 - bowlsX0;
        const singleBowlW = bowls === 2 ? (bowlsTotalW - divW) * 0.5 : bowlsTotalW;

        const bowlRanges = [];
        if (bowls === 2) {
          bowlRanges.push([bowlsX0, bowlsX0 + singleBowlW]);
          bowlRanges.push([bowlsX0 + singleBowlW + divW, bowlsX1]);
        } else {
          bowlRanges.push([bowlsX0, bowlsX1]);
        }

        bowlRanges.forEach(function (rng) {
          const hx0 = rng[0];
          const hx1 = rng[1];
          const hole = new THREE.Path();
          hole.moveTo(hx0, hy0);
          hole.lineTo(hx0, hy1);
          hole.lineTo(hx1, hy1);
          hole.lineTo(hx1, hy0);
          hole.closePath();
          outer.holes.push(hole);
        });

        const rimGeom = new THREE.ExtrudeGeometry(outer, { depth: rimT, bevelEnabled: false });
        addPart(g, rimGeom, matStainless, 0, 0, -h * 0.12);

        bowlRanges.forEach(function (rng) {
          const hx0 = rng[0];
          const hx1 = rng[1];
          const bw = hx1 - hx0;
          const bcx = (hx0 + hx1) * 0.5;
          addPart(g, unitBox, matStainless, bcx, bcy, -h * 0.12 - bowlH + rimT * 0.5, bw, bd, rimT);
          addPart(g, unitBox, matStainless, hx0, bcy, -h * 0.12 - bowlH * 0.5, rimT, bd, bowlH);
          addPart(g, unitBox, matStainless, hx1, bcy, -h * 0.12 - bowlH * 0.5, rimT, bd, bowlH);
          addPart(g, unitBox, matStainless, bcx, hy0, -h * 0.12 - bowlH * 0.5, bw, rimT, bowlH);
          addPart(g, unitBox, matStainless, bcx, hy1, -h * 0.12 - bowlH * 0.5, bw, rimT, bowlH);
          addPart(g, cylZ(0.032, 0.032, 0.008, 10), matDarkMetal, bcx, bcy, -h * 0.12 - bowlH + rimT + 0.004);
        });

        if (hasDrainer && drainerW > 0.05) {
          const dcx = drainerLeft ? usableX0 + drainerW * 0.5 : usableX1 - drainerW * 0.5;
          addPart(g, unitBox, matStainless, dcx, bcy, -h * 0.12 + rimT + 0.003, drainerW * 0.94, bd * 0.92, 0.006);
          for (let r = -2; r <= 2; r++) {
            addPart(g, unitBox, matChrome, dcx, bcy + r * (bd * 0.16), -h * 0.12 + rimT + 0.008, drainerW * 0.84, 0.012, 0.006);
          }
        }

        const tapX = (bowlsX0 + bowlsX1) * 0.5;
        const tapY = d * 0.5 - rimD * 0.8;
        const neckH = h * 0.55;
        addPart(g, cylZ(0.018, 0.022, 0.03, 8), matChrome, tapX, tapY, -h * 0.12 + rimT + 0.015);
        addPart(g, cylZ(0.011, 0.012, neckH, 8), matChrome, tapX, tapY, -h * 0.12 + rimT + neckH * 0.5);
        addPart(g, unitBox, matChrome, tapX, tapY - d * 0.14, -h * 0.12 + rimT + neckH, 0.022, d * 0.28, 0.022);
        addPart(g, cylZ(0.010, 0.010, 0.045, 8), matChrome, tapX, tapY - d * 0.27, -h * 0.12 + rimT + neckH - 0.022);
        addPart(g, unitBox, matChrome, tapX + 0.035, tapY, -h * 0.12 + rimT + 0.04, 0.055, 0.016, 0.016);
      } else if (ft.includes('BASIN') || ft.includes('LAVATORY') || ft.includes('SINK') || ft.includes('อ่าง')) {
        const rimH = h * 0.44;
        const floorT = h * 0.16;
        const rimSide = Math.min(0.05, d * 0.12);
        const rimFront = Math.min(0.05, w * 0.12);
        const rimBack = Math.min(0.11, w * 0.26);

        const outer = new THREE.Shape();
        outer.moveTo(-w * 0.48, -d * 0.48);
        outer.lineTo(w * 0.48, -d * 0.48);
        outer.lineTo(w * 0.48, d * 0.48);
        outer.lineTo(-w * 0.48, d * 0.48);
        outer.closePath();

        const hole = new THREE.Path();
        const hx0 = -w * 0.48 + rimBack;
        const hx1 = w * 0.48 - rimFront;
        const hy0 = -d * 0.48 + rimSide;
        const hy1 = d * 0.48 - rimSide;
        hole.moveTo(hx0, hy0);
        hole.lineTo(hx0, hy1);
        hole.lineTo(hx1, hy1);
        hole.lineTo(hx1, hy0);
        hole.closePath();
        outer.holes.push(hole);

        const rimGeom = new THREE.ExtrudeGeometry(outer, { depth: rimH, bevelEnabled: false });
        addPart(g, rimGeom, matCeramic, 0, 0, -h * 0.30);
        addPart(g, unitBox, matCeramic, 0, 0, -h * 0.30 - floorT * 0.5, w * 0.92, d * 0.92, floorT);
        addPart(g, cylZ(0.022, 0.022, 0.008, 8), matChrome, (hx0 + hx1) * 0.5, 0, -h * 0.30 + 0.004);

        const tapX = -w * 0.48 + rimBack * 0.5;
        addPart(g, cylZ(0.016, 0.020, h * 0.36, 8), matChrome, tapX, 0, -h * 0.30 + rimH + h * 0.18);
        addPart(g, unitBox, matChrome, tapX + w * 0.10, 0, -h * 0.30 + rimH + h * 0.35, w * 0.24, 0.030, 0.026);
        // Under-basin chrome P-trap / bottle trap & wall stub
        const drainX = (hx0 + hx1) * 0.5;
        const trapZ = -h * 0.30 - floorT;
        addPart(g, cylZ(0.016, 0.016, 0.11, 8), matChrome, drainX, 0, trapZ - 0.055);
        addPart(g, cylZ(0.028, 0.028, 0.075, 10), matChrome, drainX, 0, trapZ - 0.12);
        addPart(g, cylX(0.016, 0.016, drainX + w * 0.50, 8), matChrome, (drainX - w * 0.50) * 0.5, 0, trapZ - 0.10);
      } else if (ft.includes('SHOWER') || ft.includes('ฝักบัว')) {
        // Wall-mounted rain shower column: mixer bar, riser pipe, overhead arm & rain head
        addPart(g, cylZ(0.014, 0.014, h * 0.92, 8), matChrome, -w * 0.38, 0, -h * 0.02);
        addPart(g, unitBox, matChrome, -w * 0.34, 0, -h * 0.42, 0.09, d * 0.72, 0.055);
        addPart(g, cylY(0.018, 0.018, 0.035, 8), matChrome, -w * 0.28, -d * 0.28, -h * 0.42);
        addPart(g, cylY(0.018, 0.018, 0.035, 8), matChrome, -w * 0.28, d * 0.28, -h * 0.42);
        addPart(g, unitBox, matChrome, -w * 0.02, 0, h * 0.44, w * 0.72, 0.026, 0.026);
        addPart(g, cylZ(Math.min(w * 0.34, 0.12), Math.min(w * 0.34, 0.12), 0.025, 12), matChrome, w * 0.30, 0, h * 0.41);
      } else if (ft.includes('BIDET') || ft.includes('ฉีด')) {
        // Wall-mounted Bidet Spray: wall angle valve, holster bracket, spray head & flexible hose loop
        addPart(g, cylX(0.024, 0.024, 0.015, 10), matChrome, -w * 0.44, 0, -h * 0.05);
        addPart(g, cylX(0.014, 0.014, 0.04, 8), matChrome, -w * 0.28, 0, -h * 0.05);
        addPart(g, unitBox, matChrome, -w * 0.38, 0, h * 0.22, 0.035, 0.045, 0.045);
        addRotPart(g, cylZ(0.013, 0.011, h * 0.36, 8), matChrome, -w * 0.12, 0, h * 0.24, 0, 0.22, 0);
        addRotPart(g, cylZ(0.018, 0.013, 0.035, 8), matChrome, -w * 0.05, 0, h * 0.42, 0, 0.55, 0);
        addPart(g, unitBox, matDarkMetal, -w * 0.20, 0, h * 0.30, 0.022, 0.012, 0.05);
        addPart(g, cylZ(0.009, 0.009, h * 0.42, 8), matStainless, -w * 0.24, 0, -h * 0.18);
        addPart(g, cylZ(0.009, 0.009, h * 0.34, 8), matStainless, -w * 0.12, 0, -h * 0.14);
        addPart(g, cylY(0.010, 0.010, w * 0.16, 8), matStainless, -w * 0.18, 0, -h * 0.38);
      } else if (ft.includes('GREASE') || ft.includes('INTERCEPTOR') || ft.includes('ดักไขมัน')) {
        // Stainless / PE Grease Trap Box with removable lid, latches & inlet/outlet stubs
        addPart(g, unitBox, matStainless, 0, 0, -h * 0.05, w, d, h * 0.88);
        addPart(g, unitBox, matPanelGray, 0, 0, h * 0.43, w * 1.04, d * 1.04, h * 0.10);
        addPart(g, unitBox, matDarkMetal, -w * 0.35, 0, h * 0.49, 0.06, 0.02, 0.02);
        addPart(g, unitBox, matDarkMetal, w * 0.35, 0, h * 0.49, 0.06, 0.02, 0.02);
        addPart(g, cylX(0.03, 0.03, 0.10, 8), matChrome, -w * 0.54, 0, h * 0.16);
        addPart(g, cylX(0.03, 0.03, 0.10, 8), matChrome, w * 0.54, 0, h * 0.12);
      } else if (ft.includes('ROOFDRAIN') || ft.includes('ROOF_DRAIN') || ft.includes('GULLY') || ft.includes('SUMP')) {
        // Domed Roof Drain / Gully Sump with beehive strainer
        const r = Math.min(w, d) * 0.48;
        addPart(g, cylZ(r, r * 0.8, h * 0.55, 12), matDarkMetal, 0, 0, -h * 0.18);
        addPart(g, cylZ(r * 0.72, r * 0.92, h * 0.45, 10), matStainless, 0, 0, h * 0.25);
        addPart(g, cylZ(r * 0.42, r * 0.72, h * 0.18, 10), matDarkMetal, 0, 0, h * 0.48);
      } else if (ft.includes('FLOOR_DRAIN') || ft.includes('FLOORDRAIN') || ft.includes('FLOORTRAP') || ft.includes('FD') || ft.includes('เดรน')) {
        addPart(g, unitBox, matStainless, 0, 0, h * 0.15, w, d, h * 0.70);
        addPart(g, unitBox, matDarkMetal, 0, 0, h * 0.52, w * 0.80, d * 0.80, h * 0.12);
        for (let i = -2; i <= 2; i++) {
          addPart(g, unitBox, matStainless, 0, i * (d * 0.15), h * 0.56, w * 0.76, d * 0.06, h * 0.16);
        }
      } else {
        // Generic ceramic fixture with chamfered top deck & chrome spout
        addPart(g, unitBox, matCeramic, 0, 0, -h * 0.08, w * 0.94, d * 0.94, h * 0.84);
        addPart(g, unitBox, matPanelGray, 0, 0, h * 0.40, w, d, h * 0.16);
        addPart(g, cylZ(0.018, 0.018, 0.05, 8), matChrome, 0, 0, h * 0.49);
      }

      return wrapUpAxis(g);
    }

    // -------------------------------------------------------------------------
    // 2. Furniture & Furnishing Elements (IfcFurniture, IfcFurnishingElement)
    // -------------------------------------------------------------------------
    function createFurniture(subtype, w, d, h, extra) {
      w = w || 0.8;
      d = d || 0.8;
      h = h || 0.8;
      const s = resolveSubtypeText(subtype, extra);
      const g = new THREE.Group();

      if (s.includes('WARDROBE') || s.includes('CLOSET') || s.includes('ARMOIRE') || s.includes('LOCKER') || s.includes('ตู้เสื้อผ้า')) {
        // Wardrobe / Closet: plinth, carcass, twin flush doors with vertical reveal & bar handles
        const plinthH = Math.min(0.08, h * 0.05);
        const bodyH = h - plinthH;
        const doorT = Math.min(0.025, d * 0.05);
        addPart(g, unitBox, matDarkMetal, 0, -0.02, -h * 0.5 + plinthH * 0.5, w * 0.98, d * 0.92, plinthH);
        addPart(g, unitBox, matFurnWood, 0, -doorT * 0.5, plinthH * 0.5, w, d - doorT, bodyH);
        const doorW = w * 0.492;
        addPart(g, unitBox, matWoodLight, -w * 0.25, d * 0.5 - doorT * 0.5, plinthH * 0.5, doorW, doorT, bodyH * 0.98);
        addPart(g, unitBox, matWoodLight, w * 0.25, d * 0.5 - doorT * 0.5, plinthH * 0.5, doorW, doorT, bodyH * 0.98);
        addPart(g, unitBox, matChrome, -0.035, d * 0.5 + 0.012, plinthH * 0.5, 0.015, 0.02, Math.min(0.45, bodyH * 0.28));
        addPart(g, unitBox, matChrome, 0.035, d * 0.5 + 0.012, plinthH * 0.5, 0.015, 0.02, Math.min(0.45, bodyH * 0.28));
      } else if (s.includes('SHELF') || s.includes('BOOKCASE') || s.includes('RACK') || s.includes('ชั้นวางของ')) {
        // Open Bookcase / Shelf: side uprights, top/bottom caps, 3 intermediate shelves
        const boardT = Math.min(0.03, Math.min(w, d) * 0.08);
        addPart(g, unitBox, matFurnWood, -w * 0.5 + boardT * 0.5, 0, 0, boardT, d, h);
        addPart(g, unitBox, matFurnWood, w * 0.5 - boardT * 0.5, 0, 0, boardT, d, h);
        addPart(g, unitBox, matFurnWood, 0, -d * 0.5 + boardT * 0.4, 0, w - boardT * 2, boardT * 0.8, h);
        const levels = Math.max(3, Math.min(6, Math.round(h / 0.38)));
        for (let i = 0; i <= levels; i++) {
          const sz = -h * 0.5 + boardT * 0.5 + (i / levels) * (h - boardT);
          addPart(g, unitBox, matWoodLight, 0, boardT * 0.2, sz, w - boardT * 2, d * 0.94, boardT);
        }
      } else if (s.includes('TV_STAND') || s.includes('TV_CABINET') || s.includes('MEDIA') || s.includes('CONSOLE') || s.includes('ชั้นวางทีวี') || /\bTV\b/.test(s)) {
        // TV Stand / Media Console + low-poly flat screen on top
        const legH = Math.min(0.14, h * 0.18);
        const cabH = Math.min(0.45, h * 0.52);
        const cabZ = -h * 0.5 + legH + cabH * 0.5;
        addFourLegs(g, w, d, legH, 0.04, -h * 0.5, 0.04, matDarkMetal);
        addPart(g, unitBox, matFurnWood, 0, 0, cabZ, w, d, cabH);
        addPart(g, unitBox, matDarkMetal, 0, d * 0.46, cabZ, w * 0.34, d * 0.12, cabH * 0.65);
        addPart(g, unitBox, matWoodLight, -w * 0.34, d * 0.49, cabZ, w * 0.28, 0.02, cabH * 0.82);
        addPart(g, unitBox, matWoodLight, w * 0.34, d * 0.49, cabZ, w * 0.28, 0.02, cabH * 0.82);
        if (h >= 0.7) {
          const tvH = Math.max(0.32, h - legH - cabH - 0.06);
          const tvW = Math.min(w * 0.78, tvH * 1.75);
          addPart(g, unitBox, matDarkMetal, 0, -d * 0.05, cabZ + cabH * 0.5 + 0.03, tvW * 0.25, d * 0.25, 0.05);
          addPart(g, unitBox, matRubber, 0, -d * 0.05, cabZ + cabH * 0.5 + 0.06 + tvH * 0.5, tvW, 0.035, tvH);
        }
      } else if (s.includes('COUNTER') || s.includes('ISLAND') || s.includes('VANITY') || s.includes('PANTRY') || s.includes('เคาน์เตอร์')) {
        // Kitchen Counter / Island: toe-kick, base cabinets, overhanging stone countertop, pulls
        const kickH = Math.min(0.10, h * 0.12);
        const topT = Math.min(0.045, h * 0.06);
        const bodyH = h - kickH - topT;
        const bodyZ = -h * 0.5 + kickH + bodyH * 0.5;
        addPart(g, unitBox, matDarkMetal, 0, -0.02, -h * 0.5 + kickH * 0.5, w * 0.96, d * 0.88, kickH);
        addPart(g, unitBox, matFurnWood, 0, -0.01, bodyZ, w * 0.97, d * 0.92, bodyH);
        addPart(g, unitBox, matBedding, 0, 0, h * 0.5 - topT * 0.5, w, d, topT);
        const doors = Math.max(2, Math.round(w / 0.55));
        const dw = (w * 0.94) / doors;
        for (let i = 0; i < doors; i++) {
          const dx = -w * 0.47 + (i + 0.5) * dw;
          addPart(g, unitBox, matWoodLight, dx, d * 0.465, bodyZ, dw * 0.94, 0.02, bodyH * 0.92);
          addPart(g, unitBox, matChrome, dx, d * 0.485, bodyZ + bodyH * 0.26, Math.min(0.12, dw * 0.35), 0.015, 0.015);
        }
      } else if (s.includes('CREDENZA') || s.includes('FILECABINET') || s.includes('CABINET') || s.includes('DRAWER') || s.includes('ตู้')) {
        // Filing Cabinet / Credenza: base plinth + stacked drawer fronts with pull bars
        const plinthH = Math.min(0.06, h * 0.08);
        const bodyH = h - plinthH;
        const drawers = Math.max(2, Math.min(4, Math.round(bodyH / 0.28)));
        addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.5 + plinthH * 0.5, w * 0.95, d * 0.95, plinthH);
        addPart(g, unitBox, matPanelGray, 0, -0.01, plinthH * 0.5, w, d * 0.96, bodyH);
        const dh = bodyH / drawers;
        for (let i = 0; i < drawers; i++) {
          const dz = -h * 0.5 + plinthH + (i + 0.5) * dh;
          addPart(g, unitBox, matBedding, 0, d * 0.49, dz, w * 0.94, 0.02, dh * 0.88);
          addPart(g, unitBox, matDarkMetal, 0, d * 0.51, dz, Math.min(0.14, w * 0.3), 0.015, 0.015);
        }
      } else if (s.includes('STOOL') || s.includes('BAR_STOOL') || s.includes('สตูล')) {
        // Stool / Bar Stool: circular/square seat + 4 legs + footrest ring
        const seatT = Math.min(0.06, h * 0.12);
        const legH = h - seatT;
        const rSeat = Math.min(w, d) * 0.46;
        addPart(g, cylZ(rSeat, rSeat, seatT, 12), matFabric, 0, 0, h * 0.5 - seatT * 0.5);
        addFourLegs(g, w * 0.85, d * 0.85, legH, 0.032, -h * 0.5, 0.01, matDarkMetal);
        const ringZ = -h * 0.5 + legH * 0.35;
        addPart(g, unitBox, matChrome, 0, -d * 0.34, ringZ, w * 0.68, 0.02, 0.02);
        addPart(g, unitBox, matChrome, 0, d * 0.34, ringZ, w * 0.68, 0.02, 0.02);
        addPart(g, unitBox, matChrome, -w * 0.34, 0, ringZ, 0.02, d * 0.68, 0.02);
        addPart(g, unitBox, matChrome, w * 0.34, 0, ringZ, 0.02, d * 0.68, 0.02);
      } else if (s.includes('BENCH') || s.includes('ม้านั่ง')) {
        // Dining / Park Bench: elongated plank seat + 4 legs + center stretcher
        const topT = Math.min(0.055, h * 0.14);
        const legH = h - topT;
        addPart(g, unitBox, matFurnWood, 0, 0, h * 0.5 - topT * 0.5, w, d, topT);
        addFourLegs(g, w, d, legH, 0.045, -h * 0.5, 0.02, matDarkMetal);
        addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.5 + legH * 0.35, w * 0.82, 0.03, 0.03);
      } else if (s.includes('CHAIR') || s.includes('SEAT') || s.includes('เก้าอี้')) {
        const isOffice = /OFFICE|SWIVEL|TASK|ERGONOMIC|ทำงาน/.test(s);
        const seatH = Math.min(0.46, h * 0.52);
        const seatT = 0.05;
        const backH = Math.max(0.25, h - seatH);
        if (isOffice) {
          // 5-star caster base + gas lift cylinder + seat + armrests + curved backrest
          const baseZ = -h * 0.5 + 0.04;
          const rBase = Math.min(w, d) * 0.45;
          for (let k = 0; k < 5; k++) {
            const ang = (k * 2 * Math.PI) / 5;
            addRotPart(g, unitBox, matDarkMetal, Math.cos(ang) * rBase * 0.5, Math.sin(ang) * rBase * 0.5, baseZ, 0, 0, ang, rBase, 0.035, 0.035);
            addPart(g, cylZ(0.022, 0.022, 0.035, 8), matRubber, Math.cos(ang) * rBase * 0.9, Math.sin(ang) * rBase * 0.9, -h * 0.5 + 0.018);
          }
          addPart(g, cylZ(0.028, 0.032, seatH - seatT - 0.03, 10), matChrome, 0, 0, -h * 0.5 + (seatH - seatT) * 0.5 + 0.015);
          addPart(g, unitBox, matFabric, 0, 0, -h * 0.5 + seatH - seatT * 0.5, w * 0.84, d * 0.82, seatT);
          addPart(g, unitBox, matFabric, 0, -d * 0.38, -h * 0.5 + seatH + backH * 0.48, w * 0.78, 0.05, backH * 0.88);
          [-1, 1].forEach(function (side) {
            addPart(g, unitBox, matDarkMetal, side * w * 0.44, 0, -h * 0.5 + seatH + 0.11, 0.03, 0.03, 0.18);
            addPart(g, unitBox, matRubber, side * w * 0.44, 0.02, -h * 0.5 + seatH + 0.20, 0.05, d * 0.42, 0.025);
          });
        } else {
          // Dining / Meeting Chair: 4 legs, cushioned seat, rear backrest posts & panel
          const legH = seatH - seatT;
          addFourLegs(g, w, d, legH, 0.035, -h * 0.5, 0.02, matFurnWood);
          addPart(g, unitBox, matFabric, 0, 0, -h * 0.5 + seatH - seatT * 0.5, w * 0.96, d * 0.94, seatT);
          addPart(g, unitBox, matFurnWood, -w * 0.40, -d * 0.44, -h * 0.5 + seatH + backH * 0.5, 0.035, 0.035, backH);
          addPart(g, unitBox, matFurnWood, w * 0.40, -d * 0.44, -h * 0.5 + seatH + backH * 0.5, 0.035, 0.035, backH);
          addPart(g, unitBox, matFabric, 0, -d * 0.43, -h * 0.5 + seatH + backH * 0.62, w * 0.88, 0.035, backH * 0.62);
        }
      } else if (s.includes('TABLE') || s.includes('DESK') || s.includes('โต๊ะ')) {
        const topT = Math.min(0.06, h * 0.12);
        const legW = Math.min(0.07, Math.min(w, d) * 0.12);
        addPart(g, unitBox, matFurnWood, 0, 0, h * 0.5 - topT * 0.5, w, d, topT);
        addFourLegs(g, w, d, h - topT, legW, -h * 0.5, w * 0.04, matFurnWood);
      } else if (s.includes('BED') || s.includes('เตียง')) {
        const frameH = h * 0.34;
        const mattH = h * 0.28;
        const headH = Math.max(h * 0.95, 0.85);
        const headD = Math.min(0.10, d * 0.08);
        addPart(g, unitBox, matFurnWood, 0, 0, -h * 0.5 + frameH * 0.5, w, d, frameH);
        addPart(g, unitBox, matCeramic, 0, headD * 0.4, -h * 0.5 + frameH + mattH * 0.5, w * 0.94, d * 0.92, mattH);
        addPart(g, unitBox, matBedding, 0, d * 0.15, -h * 0.5 + frameH + mattH + 0.015, w * 0.95, d * 0.62, 0.035);
        addPart(g, unitBox, matFurnWood, 0, -d * 0.5 + headD * 0.5, -h * 0.5 + headH * 0.5, w, headD, headH);
        const pilW = Math.min(0.55, w * 0.36);
        const pilD = Math.min(0.36, d * 0.20);
        const pilZ = -h * 0.5 + frameH + mattH + 0.055;
        addPart(g, unitBox, matBedding, -w * 0.24, -d * 0.32, pilZ, pilW, pilD, 0.11);
        addPart(g, unitBox, matBedding, w * 0.24, -d * 0.32, pilZ, pilW, pilD, 0.11);
      } else if (s.includes('SOFA') || s.includes('COUCH') || s.includes('โซฟา')) {
        const legH = Math.min(0.10, h * 0.14);
        const seatH = h * 0.44;
        const armW = Math.min(0.16, Math.min(w, d) * 0.18);
        const backD = Math.min(0.20, Math.min(w, d) * 0.24);
        const isLongAlongX = w >= d;
        addFourLegs(g, w, d, legH, 0.05, -h * 0.5, w * 0.03, matDarkMetal);
        if (isLongAlongX) {
          addPart(g, unitBox, matFabric, 0, 0, -h * 0.5 + legH + (seatH - legH) * 0.5, w, d, seatH - legH);
          addPart(g, unitBox, matFabric, 0, -d * 0.5 + backD * 0.5, -h * 0.5 + seatH + (h - seatH) * 0.5, w - armW * 2, backD, h - seatH);
          addPart(g, unitBox, matFabric, -w * 0.5 + armW * 0.5, 0, -h * 0.5 + legH + (h * 0.72 - legH) * 0.5, armW, d, h * 0.72 - legH);
          addPart(g, unitBox, matFabric, w * 0.5 - armW * 0.5, 0, -h * 0.5 + legH + (h * 0.72 - legH) * 0.5, armW, d, h * 0.72 - legH);
          const innerW = (w - armW * 2) / 3;
          for (let i = -1; i <= 1; i++) {
            addPart(g, unitBox, matBedding, i * innerW, backD * 0.35, -h * 0.5 + seatH + 0.04, innerW * 0.94, (d - backD) * 0.92, 0.08);
          }
        } else {
          addPart(g, unitBox, matFabric, 0, 0, -h * 0.5 + legH + (seatH - legH) * 0.5, w, d, seatH - legH);
          addPart(g, unitBox, matFabric, w * 0.5 - backD * 0.5, 0, -h * 0.5 + seatH + (h - seatH) * 0.5, backD, d - armW * 2, h - seatH);
          addPart(g, unitBox, matFabric, 0, -d * 0.5 + armW * 0.5, -h * 0.5 + legH + (h * 0.72 - legH) * 0.5, w, armW, h * 0.72 - legH);
          addPart(g, unitBox, matFabric, 0, d * 0.5 - armW * 0.5, -h * 0.5 + legH + (h * 0.72 - legH) * 0.5, w, armW, h * 0.72 - legH);
          const innerD = (d - armW * 2) / 3;
          for (let i = -1; i <= 1; i++) {
            addPart(g, unitBox, matBedding, -backD * 0.35, i * innerD, -h * 0.5 + seatH + 0.04, (w - backD) * 0.92, innerD * 0.94, 0.08);
          }
        }
      } else if (s.includes('FRIDGE') || s.includes('REFRIG') || s.includes('ตู้เย็น')) {
        const doorT = Math.min(0.05, d * 0.08);
        const bodyD = d - doorT;
        addPart(g, unitBox, matStainless, 0, -doorT * 0.5, 0, w, bodyD, h);
        addPart(g, unitBox, matChrome, 0, d * 0.5 - doorT * 0.5, h * 0.28, w * 0.98, doorT, h * 0.38);
        addPart(g, unitBox, matChrome, 0, d * 0.5 - doorT * 0.5, -h * 0.19, w * 0.98, doorT, h * 0.56);
        addPart(g, unitBox, matDarkMetal, -w * 0.38, d * 0.5 + 0.015, h * 0.25, 0.02, 0.025, h * 0.22);
        addPart(g, unitBox, matDarkMetal, -w * 0.38, d * 0.5 + 0.015, -h * 0.12, 0.02, 0.025, h * 0.32);
      } else {
        // Framed low-poly furniture block (plinth + bevel top)
        addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.45, w * 0.94, d * 0.94, h * 0.10);
        addPart(g, unitBox, matFurnWood, 0, 0, h * 0.02, w, d, h * 0.84);
        addPart(g, unitBox, matWoodLight, 0, 0, h * 0.47, w * 1.02, d * 1.02, h * 0.06);
      }

      return wrapUpAxis(g);
    }

    // -------------------------------------------------------------------------
    // 3. Architectural & Structural Accessories (IfcChimney, IfcDiscreteAccessory, Door/Window HW)
    // -------------------------------------------------------------------------
    function createArchitectural(subtype, w, d, h, extra) {
      w = w || 0.5;
      d = d || 0.5;
      h = h || 1.0;
      const s = resolveSubtypeText(subtype, extra);
      const g = new THREE.Group();

      if (s.includes('CHIMNEY') || s.includes('FLUE') || s.includes('ปล่องไฟ')) {
        // Chimney: brick shaft + corbelled stone crown + flue pot + rain hood on 4 posts
        const shaftH = h * 0.78;
        const crownH = h * 0.08;
        const flueH = h * 0.10;
        addPart(g, unitBox, matBrick, 0, 0, -h * 0.5 + shaftH * 0.5, w * 0.90, d * 0.90, shaftH);
        addPart(g, unitBox, matConcrete, 0, 0, -h * 0.5 + shaftH + crownH * 0.5, w * 1.04, d * 1.04, crownH);
        const flueR = Math.min(w, d) * 0.22;
        const flueZ = -h * 0.5 + shaftH + crownH + flueH * 0.5;
        addPart(g, cylZ(flueR, flueR * 1.05, flueH, 10), matDarkMetal, 0, 0, flueZ);
        const postH = h * 0.06;
        const capZ = h * 0.5 - 0.015;
        [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (p) {
          addPart(g, unitBox, matSteel, p[0] * flueR * 0.85, p[1] * flueR * 0.85, capZ - postH * 0.5, 0.018, 0.018, postH);
        });
        addPart(g, cylZ(flueR * 0.3, flueR * 1.55, 0.035, 8), matDarkMetal, 0, 0, capZ);
      } else if (s.includes('GUSSET')) {
        // Steel gusset plate: base flange + triangular web + bolts
        const t = Math.min(0.025, Math.min(w, d) * 0.15);
        addPart(g, unitBox, matSteel, 0, 0, -h * 0.5 + t * 0.5, w, d, t);
        const shape = new THREE.Shape();
        shape.moveTo(-w * 0.45, 0);
        shape.lineTo(w * 0.45, 0);
        shape.lineTo(-w * 0.45, h - t);
        shape.closePath();
        const webGeom = new THREE.ExtrudeGeometry(shape, { depth: t, bevelEnabled: false });
        webGeom.rotateX(Math.PI / 2);
        addPart(g, webGeom, matSteel, 0, t * 0.5, -h * 0.5 + t);
        [[-0.3, -0.3], [0.3, -0.3], [-0.3, 0.3], [0.3, 0.3]].forEach(function (b) {
          addPart(g, cylZ(0.014, 0.014, t * 1.6, 6), matChrome, b[0] * w, b[1] * d, -h * 0.5 + t * 1.1);
        });
      } else if (s.includes('BRACKET') || s.includes('CLIP')) {
        // L-angle mounting bracket with diagonal knee-brace
        const t = Math.max(0.012, Math.min(w, d, h) * 0.10);
        addPart(g, unitBox, matSteel, -w * 0.5 + t * 0.5, 0, 0, t, d, h);
        addPart(g, unitBox, matSteel, 0, 0, h * 0.5 - t * 0.5, w, d, t);
        addRotPart(g, unitBox, matDarkMetal, -w * 0.05, 0, 0, 0, -Math.PI / 4, 0, w * 0.9, t * 0.8, t * 1.2);
      } else {
        // Anchor Bolt / Baseplate / Shoe (IfcDiscreteAccessory default)
        const plateH = Math.min(0.04, h * 0.16);
        const groutH = Math.min(0.03, h * 0.12);
        addPart(g, unitBox, matConcrete, 0, 0, -h * 0.5 + groutH * 0.5, w * 1.06, d * 1.06, groutH);
        addPart(g, unitBox, matSteel, 0, 0, -h * 0.5 + groutH + plateH * 0.5, w, d, plateH);
        const boltR = Math.max(0.012, Math.min(w, d) * 0.06);
        const boltH = Math.max(0.04, h - groutH - plateH);
        const bz = -h * 0.5 + groutH + plateH + boltH * 0.5;
        [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (b) {
          addPart(g, cylZ(boltR, boltR, boltH, 6), matChrome, b[0] * w * 0.34, b[1] * d * 0.34, bz);
          addPart(g, cylZ(boltR * 1.6, boltR * 1.6, plateH * 0.5, 6), matDarkMetal, b[0] * w * 0.34, b[1] * d * 0.34, -h * 0.5 + groutH + plateH * 1.25);
        });
        addPart(g, cylZ(Math.min(w, d) * 0.18, Math.min(w, d) * 0.22, boltH * 0.55, 8), matSteel, 0, 0, -h * 0.5 + groutH + plateH + boltH * 0.28);
      }

      return wrapUpAxis(g);
    }

    function createDoorHardware(w, d, h, extra) {
      w = w || 0.9;
      d = d || 0.05;
      h = h || 2.1;
      const ex = extra || {};
      const opType = String(ex.operation_type || '').toUpperCase();
      const isSliding = opType.includes('SLIDING');
      const isDouble = opType.includes('DOUBLE');
      const g = new THREE.Group();

      if (isSliding) {
        // Overhead track rail hood + vertical D-pull handles on meeting stiles
        addPart(g, unitBox, matDarkMetal, 0, 0, h * 0.5 - 0.025, w * 0.96, Math.max(0.07, d * 0.6), 0.045);
        [-1, 1].forEach(function (side) {
          addPart(g, unitBox, matChrome, w * 0.04, side * 0.036, 0, 0.018, 0.022, 0.24);
        });
      } else {
        const handleXPositions = isDouble ? [-0.06, 0.06] : [w * 0.36];
        const handleZ = -h * 0.04;
        const leafD = Math.max(0.04, d);
        handleXPositions.forEach(function (hx) {
          const dir = hx < 0 ? -1 : 1;
          [-1, 1].forEach(function (face) {
            const fy = face * (leafD * 0.5 + 0.006);
            addPart(g, unitBox, matChrome, hx, fy, handleZ, 0.042, 0.010, 0.14);
            addPart(g, cylY(0.009, 0.009, 0.038, 8), matChrome, hx, fy + face * 0.019, handleZ + 0.02);
            addPart(g, unitBox, matChrome, hx - dir * 0.055, fy + face * 0.038, handleZ + 0.02, 0.11, 0.016, 0.018);
            addPart(g, cylY(0.011, 0.011, 0.014, 8), matBrass, hx, fy + face * 0.008, handleZ - 0.038);
          });
        });
        // Stainless bottom kickplate
        addPart(g, unitBox, matStainless, 0, 0, -h * 0.5 + 0.08, w * 0.84, leafD + 0.006, 0.14);
      }

      return wrapUpAxis(g);
    }

    function createWindowHardware(w, d, h, extra) {
      w = w || 1.2;
      d = d || 0.15;
      h = h || 1.2;
      const ex = extra || {};
      const opType = String(ex.operation_type || '').toUpperCase();
      const g = new THREE.Group();
      if (opType.includes('VOID') || opType.includes('OPENING')) {
        return wrapUpAxis(g);
      }
      // Exterior projecting window sill + interior casement/sliding latch handle
      addPart(g, unitBox, matDarkMetal, 0, -d * 0.5 - 0.02, -h * 0.5 + 0.015, w + 0.06, 0.05, 0.028);
      addPart(g, unitBox, matChrome, w * 0.04, 0.025, 0, 0.024, 0.022, 0.09);
      addPart(g, unitBox, matChrome, w * 0.04, 0.042, -0.02, 0.018, 0.022, 0.065);
      return wrapUpAxis(g);
    }

    // -------------------------------------------------------------------------
    // 4. MEP, HVAC, Lighting, Energy, Valves & Fittings
    // -------------------------------------------------------------------------
    function createDistributionPort(flowDirection, diam, extra) {
      const r = Math.max(0.035, Math.min(0.20, Number(diam || 0.10) * 0.65));
      const dir = String(flowDirection || 'SOURCEANDSINK').toUpperCase();
      let mat = matSafetyYellow;
      if (dir === 'SOURCE') mat = matSafetyGreen;
      else if (dir === 'SINK') mat = matTankBlue;

      const g = new THREE.Group();
      addPart(g, cylZ(r * 1.15, r * 1.15, r * 0.45, 10), matDarkMetal, 0, 0, 0);
      if (dir === 'SOURCE') {
        addPart(g, cylZ(0.002, r * 0.95, r * 1.7, 10), mat, 0, 0, r * 1.0);
      } else if (dir === 'SINK') {
        addPart(g, cylZ(r * 0.95, 0.002, r * 1.7, 10), mat, 0, 0, -r * 0.6);
      } else {
        addPart(g, cylZ(0.002, r * 0.9, r * 1.3, 10), mat, 0, 0, r * 0.85);
        addPart(g, cylZ(r * 0.9, 0.002, r * 1.3, 10), mat, 0, 0, -r * 0.85);
      }
      return wrapUpAxis(g);
    }

    function createMEP(subtype, w, d, h, extra) {
      const optsExtra = extra || {};
      const s = resolveSubtypeText(subtype, optsExtra);
      const g = new THREE.Group();

      if (s.includes('SEPTIC') || s.includes('SAT') || s.includes('ถังแซท') || s.includes('ถังบำบัด')) {
        const pTank = (optsExtra.properties && optsExtra.properties.Pset_TankCommon) || {};
        const capLiters = Number(optsExtra.capacity_liters || optsExtra.capacityLiters || pTank.capacity_liters || (optsExtra.capacity_m3 ? optsExtra.capacity_m3 * 1000 : 0));
        let diam = Math.min(w || 1.2, d || 1.2);
        let tankH = h || 1.45;
        if (capLiters > 0 && (!w || !h || (w === 1.0 && h === 1.45))) {
          const volM3 = capLiters / 1000.0;
          diam = Math.cbrt((4.0 * volM3) / (Math.PI * 1.15));
          tankH = diam * 1.15;
        }
        const r = diam * 0.5;
        const neckH = tankH * 0.14;
        const domeH = tankH * 0.14;
        const bodyH = tankH - neckH - domeH;
        addPart(g, cylZ(r, r * 0.94, bodyH, 16), matDarkMetal, 0, 0, -tankH * 0.5 + bodyH * 0.5);
        [-0.25, 0.05, 0.30].forEach(function (f) {
          addPart(g, cylZ(r * 1.04, r * 1.04, tankH * 0.04, 16), matDarkMetal, 0, 0, -tankH * 0.5 + bodyH * (0.5 + f));
        });
        addPart(g, cylZ(r * 0.45, r, domeH, 16), matDarkMetal, 0, 0, -tankH * 0.5 + bodyH + domeH * 0.5);
        addPart(g, cylZ(r * 0.40, r * 0.40, neckH, 14), matPanelGray, 0, 0, tankH * 0.5 - neckH * 0.5);
        addPart(g, cylZ(r * 0.43, r * 0.43, 0.03, 14), matChrome, 0, 0, tankH * 0.5 - 0.015);
        addPart(g, cylZ(0.05, 0.05, 0.12, 8), matChrome, r + 0.04, 0, tankH * 0.18);
        addPart(g, cylZ(0.05, 0.05, 0.12, 8), matChrome, -r - 0.04, 0, tankH * 0.12);
      } else if (s.includes('TANK') || s.includes('ถังเก็บน้ำ')) {
        const pTank = (optsExtra.properties && optsExtra.properties.Pset_TankCommon) || {};
        const capLiters = Number(optsExtra.capacity_liters || optsExtra.capacityLiters || pTank.capacity_liters || (optsExtra.capacity_m3 ? optsExtra.capacity_m3 * 1000 : 0));
        let diam = Math.min(w || 1.0, d || 1.0);
        let tankH = h || 1.5;
        if (capLiters > 0 && (!w || !h || (w === 1.0 && h === 1.5))) {
          const volM3 = capLiters / 1000.0;
          diam = Math.cbrt((4.0 * volM3) / (Math.PI * 1.45));
          tankH = diam * 1.45;
        }
        const r = diam * 0.5;
        const bodyH = tankH * 0.84;
        const domeH = tankH * 0.10;
        const lidH = tankH * 0.06;
        addPart(g, cylZ(r, r, bodyH, 16), matTankBlue, 0, 0, -tankH * 0.5 + bodyH * 0.5);
        [-0.25, 0.0, 0.25].forEach(function (f) {
          addPart(g, cylZ(r * 1.025, r * 1.025, tankH * 0.03, 16), matTankBlue, 0, 0, -tankH * 0.5 + bodyH * (0.5 + f));
        });
        addPart(g, cylZ(r * 0.55, r, domeH, 16), matTankBlue, 0, 0, -tankH * 0.5 + bodyH + domeH * 0.5);
        addPart(g, cylZ(r * 0.42, r * 0.44, lidH, 12), matDarkMetal, 0, 0, tankH * 0.5 - lidH * 0.5);
        addPart(g, cylZ(0.02, 0.02, 0.08, 8), matChrome, r + 0.03, 0, -tankH * 0.38);
        addPart(g, cylZ(0.02, 0.02, 0.08, 8), matChrome, r + 0.03, 0, tankH * 0.25);
      } else if (s.includes('CASSETTE')) {
        // 4-Way Ceiling Cassette AC Unit
        w = w || 0.84; d = d || 0.84; h = h || 0.28;
        addPart(g, unitBox, matPanelGray, 0, 0, h * 0.10, w * 0.82, d * 0.82, h * 0.78);
        addPart(g, unitBox, matPlasticWhite, 0, 0, -h * 0.42, w, d, h * 0.14);
        addPart(g, unitBox, matPanelGray, 0, 0, -h * 0.50, w * 0.52, d * 0.52, 0.015);
        addPart(g, unitBox, matDarkMetal, 0, -d * 0.38, -h * 0.50, w * 0.68, 0.04, 0.015);
        addPart(g, unitBox, matDarkMetal, 0, d * 0.38, -h * 0.50, w * 0.68, 0.04, 0.015);
        addPart(g, unitBox, matDarkMetal, -w * 0.38, 0, -h * 0.50, 0.04, d * 0.68, 0.015);
        addPart(g, unitBox, matDarkMetal, w * 0.38, 0, -h * 0.50, 0.04, d * 0.68, 0.015);
      } else if (s.includes('CONCEALED') || s.includes('FCU')) {
        // Concealed Ducted AC / Fan Coil Unit
        w = w || 1.0; d = d || 0.55; h = h || 0.28;
        addPart(g, unitBox, matStainless, 0, 0, 0, w, d * 0.86, h);
        addPart(g, unitBox, matDarkMetal, 0, d * 0.47, 0, w * 0.86, d * 0.10, h * 0.72);
        addPart(g, unitBox, matPanelGray, w * 0.53, 0, 0, 0.06, d * 0.55, h * 0.72);
        addPart(g, cylY(0.03, 0.03, 0.08, 8), matCopper, -w * 0.53, d * 0.15, -h * 0.2);
      } else if (s.includes('AC_OUTDOOR') || s.includes('CONDENSER') || s.includes('คอยร้อน')) {
        w = w || 0.80; d = d || 0.30; h = h || 0.55;
        addPart(g, unitBox, matPlasticWhite, 0, 0, 0, w, d, h);
        const fanR = Math.min(w * 0.28, h * 0.38);
        addPart(g, cylY(fanR, fanR, 0.02, 14), matDarkMetal, -w * 0.14, d * 0.505, 0);
        addPart(g, unitBox, matPanelGray, w * 0.28, d * 0.502, 0, w * 0.28, 0.015, h * 0.72);
        addPart(g, unitBox, matDarkMetal, -w * 0.32, -d * 0.05, -h * 0.5 - 0.02, 0.04, d * 0.9, 0.04);
        addPart(g, unitBox, matDarkMetal, w * 0.32, -d * 0.05, -h * 0.5 - 0.02, 0.04, d * 0.9, 0.04);
      } else if (s.includes('AC_INDOOR') || s.includes('SPLIT') || s.includes('EVAPORATOR') || s.includes('AIR_CONDITIONER') || s.includes('แอร์')) {
        w = w || 0.90; d = d || 0.22; h = h || 0.30;
        addPart(g, unitBox, matPlasticWhite, 0, 0, 0, w, d, h);
        addPart(g, unitBox, matDarkMetal, 0, d * 0.46, -h * 0.32, w * 0.90, 0.025, h * 0.14);
        addPart(g, unitBox, matPanelGray, 0, d * 0.505, h * 0.12, w * 0.88, 0.01, 0.012);
        addPart(g, unitBox, matDarkMetal, w * 0.34, d * 0.506, -h * 0.06, 0.06, 0.008, 0.025);
      } else if (s.includes('LIGHT') || s.includes('DOWNLIGHT') || s.includes('LED_TUBE') || s.includes('BATTEN') || s.includes('PENDANT') || s.includes('SCONCE') || s.includes('FLOODLIGHT') || s.includes('POINTSOURCE') || s.includes('DIRECTIONSOURCE') || s.includes('SECURITYLIGHTING') || s.includes('LAMP') || s.includes('โคมไฟ')) {
        w = w || 0.18; d = d || 0.18; h = h || 0.08;
        if (s.includes('LED_TUBE') || s.includes('BATTEN') || s.includes('LINEAR') || w > d * 2.5) {
          // Linear LED Batten / Tube
          const barLen = Math.max(w, d);
          const barW = Math.min(w, d);
          addPart(g, unitBox, matPanelGray, 0, 0, h * 0.25, barLen, barW * 0.72, h * 0.48);
          addPart(g, cylX(barW * 0.28, barW * 0.28, barLen * 0.94, 10), matWarmGlow, 0, 0, -h * 0.18);
          addPart(g, unitBox, matPlasticWhite, -barLen * 0.48, 0, 0, barLen * 0.04, barW * 0.8, h * 0.8);
          addPart(g, unitBox, matPlasticWhite, barLen * 0.48, 0, 0, barLen * 0.04, barW * 0.8, h * 0.8);
        } else if (s.includes('PENDANT') || s.includes('CHANDELIER')) {
          // Pendant Lamp: ceiling canopy + cord + dome shade + glowing bulb
          const rShade = Math.min(w, d) * 0.48;
          addPart(g, cylZ(rShade * 0.35, rShade * 0.35, 0.03, 10), matDarkMetal, 0, 0, h * 0.5 - 0.015);
          addPart(g, cylZ(0.008, 0.008, h * 0.55, 6), matDarkMetal, 0, 0, h * 0.20);
          addPart(g, cylZ(rShade * 0.35, rShade, h * 0.32, 12), matDarkMetal, 0, 0, -h * 0.22);
          addPart(g, cylZ(rShade * 0.45, rShade * 0.30, h * 0.12, 10), matWarmGlow, 0, 0, -h * 0.42);
        } else if (s.includes('WALL_LAMP') || s.includes('SCONCE')) {
          // Wall Sconce: mounting plate + arm + flared shade
          addPart(g, unitBox, matDarkMetal, 0, -d * 0.42, 0, w * 0.55, d * 0.16, h * 0.55);
          addPart(g, cylY(0.012, 0.012, d * 0.45, 8), matChrome, 0, -d * 0.14, 0);
          addPart(g, cylZ(Math.min(w, d) * 0.36, Math.min(w, d) * 0.46, h * 0.52, 10), matWarmGlow, 0, d * 0.18, h * 0.08);
        } else if (s.includes('FLOOD') || s.includes('DIRECTION') || s.includes('SPOT')) {
          // Floodlight / Spotlight: U-yoke + finned die-cast head + luminous face
          addPart(g, unitBox, matDarkMetal, 0, -d * 0.15, h * 0.36, w * 0.88, 0.025, 0.025);
          addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.05, w * 0.85, d * 0.65, h * 0.65);
          addPart(g, unitBox, matWarmGlow, 0, d * 0.34, -h * 0.05, w * 0.72, 0.02, h * 0.52);
        } else if (s.includes('SECURITY') || s.includes('EMERGENCY')) {
          // Emergency / Exit Light with twin bug-eye heads
          addPart(g, unitBox, matPlasticWhite, 0, 0, -h * 0.15, w, d * 0.8, h * 0.56);
          addPart(g, unitBox, matSafetyGreen, 0, d * 0.41, -h * 0.15, w * 0.6, 0.01, h * 0.25);
          addPart(g, cylY(w * 0.12, w * 0.15, d * 0.55, 8), matWarmGlow, -w * 0.30, d * 0.1, h * 0.30);
          addPart(g, cylY(w * 0.12, w * 0.15, d * 0.55, 8), matWarmGlow, w * 0.30, d * 0.1, h * 0.30);
        } else {
          // Recessed Downlight: outer trim bezel + baffle housing + glowing LED lens
          const r = Math.min(w, d) * 0.5;
          addPart(g, cylZ(r * 0.78, r * 0.78, h * 0.78, 12), matDarkMetal, 0, 0, h * 0.10);
          addPart(g, cylZ(r, r, Math.max(0.012, h * 0.18), 14), matPlasticWhite, 0, 0, -h * 0.40);
          addPart(g, cylZ(r * 0.68, r * 0.68, 0.014, 12), matWarmGlow, 0, 0, -h * 0.48);
        }
      } else if (s.includes('KITCHEN_HOOD') || s.includes('RANGE_HOOD')) {
        w = w || 0.90; d = d || 0.50; h = h || 0.60;
        addPart(g, unitBox, matStainless, 0, 0, -h * 0.35, w, d, h * 0.28);
        addPart(g, unitBox, matStainless, 0, -d * 0.16, h * 0.14, w * 0.36, d * 0.48, h * 0.72);
        addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.495, w * 0.82, d * 0.74, 0.015);
      } else if (s.includes('DIFFUSER') || s.includes('GRILLE') || s.includes('REGISTER') || s.includes('LOUVRE') || s.includes('AIR_TERMINAL') || s.includes('AIRTERMINAL')) {
        w = w || 0.60; d = d || 0.60; h = h || 0.18;
        if (s.includes('GRILLE') || s.includes('LOUVRE') || s.includes('REGISTER')) {
          // Return / Supply Grille or Weather Louvre with parallel louver slats
          addPart(g, unitBox, matPanelGray, 0, 0, h * 0.20, w * 0.88, d * 0.88, h * 0.55);
          addPart(g, unitBox, matPlasticWhite, 0, 0, -h * 0.35, w, d, Math.max(0.02, h * 0.22));
          const slats = Math.max(3, Math.min(8, Math.round(d / 0.07)));
          for (let i = 0; i < slats; i++) {
            const sy = -d * 0.36 + (i / Math.max(1, slats - 1)) * (d * 0.72);
            addRotPart(g, unitBox, matDarkMetal, 0, sy, -h * 0.46, 0.35, 0, 0, w * 0.82, 0.012, 0.025);
          }
        } else {
          // 4-Way Ceiling Supply Diffuser: neck plenum + 3 stepped concentric cones
          addPart(g, cylZ(Math.min(w, d) * 0.24, Math.min(w, d) * 0.24, h * 0.48, 12), matStainless, 0, 0, h * 0.26);
          [0.98, 0.72, 0.46].forEach(function (frac, idx) {
            addPart(g, unitBox, matPlasticWhite, 0, 0, -h * 0.15 - idx * (h * 0.14), w * frac, d * frac, h * 0.10);
          });
        }
      } else if (s.includes('DAMPER')) {
        // HVAC Damper: flanged duct sleeve + angled parallel blades + actuator box
        w = w || 0.45; d = d || 0.30; h = h || 0.35;
        const t = 0.02;
        addPart(g, unitBox, matStainless, -w * 0.5 + t * 0.5, 0, 0, t, d, h);
        addPart(g, unitBox, matStainless, w * 0.5 - t * 0.5, 0, 0, t, d, h);
        addPart(g, unitBox, matStainless, 0, 0, h * 0.5 - t * 0.5, w, d, t);
        addPart(g, unitBox, matStainless, 0, 0, -h * 0.5 + t * 0.5, w, d, t);
        for (let b = -1; b <= 1; b++) {
          addRotPart(g, unitBox, matPanelGray, 0, 0, b * (h * 0.24), 0.45, 0, 0, w * 0.86, d * 0.85, 0.014);
        }
        const actMat = s.includes('FIRE') ? matSafetyRed : matSafetyYellow;
        addPart(g, unitBox, actMat, w * 0.5 + 0.055, 0, h * 0.15, 0.09, d * 0.45, h * 0.38);
      } else if (s.includes('VALVE') || s.includes('วาล์ว')) {
        // Gate / Ball / Check Valve: flanged body + bonnet stem + red handwheel or lever
        w = w || 0.24; d = d || 0.16; h = h || 0.26;
        const pipeR = Math.min(d, h) * 0.24;
        addPart(g, cylX(pipeR, pipeR, w, 10), matBrass, 0, 0, -h * 0.15);
        addPart(g, cylX(pipeR * 1.45, pipeR * 1.45, 0.02, 10), matDarkMetal, -w * 0.44, 0, -h * 0.15);
        addPart(g, cylX(pipeR * 1.45, pipeR * 1.45, 0.02, 10), matDarkMetal, w * 0.44, 0, -h * 0.15);
        addPart(g, cylZ(pipeR * 0.55, pipeR * 0.75, h * 0.48, 8), matBrass, 0, 0, h * 0.12);
        if (s.includes('BALL')) {
          addPart(g, unitBox, matSafetyRed, w * 0.16, 0, h * 0.40, w * 0.45, 0.022, 0.022);
        } else {
          addPart(g, cylZ(Math.min(w, d) * 0.42, Math.min(w, d) * 0.42, 0.022, 12), matSafetyRed, 0, 0, h * 0.42);
        }
      } else if (s.includes('FLOWFITTING') || s.includes('FLOW_FITTING') || s.includes('PIPE_FITTING') || s.includes('PIPEFITTING') || s.includes('ELBOW') || s.includes('TEE') || s.includes('REDUCER') || s.includes('FLANGE')) {
        w = w || 0.20; d = d || 0.20; h = h || 0.20;
        const r = Math.min(w, d, h) * 0.28;
        if (s.includes('TEE')) {
          addPart(g, cylX(r, r, w, 10), matTankBlue, 0, 0, 0);
          addPart(g, cylY(r, r, d * 0.55, 10), matTankBlue, 0, d * 0.22, 0);
          addPart(g, cylX(r * 1.25, r * 1.25, 0.025, 10), matDarkMetal, -w * 0.46, 0, 0);
          addPart(g, cylX(r * 1.25, r * 1.25, 0.025, 10), matDarkMetal, w * 0.46, 0, 0);
          addPart(g, cylY(r * 1.25, r * 1.25, 0.025, 10), matDarkMetal, 0, d * 0.46, 0);
        } else if (s.includes('REDUCER')) {
          addPart(g, cylX(r * 0.65, r * 1.25, w, 12), matTankBlue, 0, 0, 0);
          addPart(g, cylX(r * 1.38, r * 1.38, 0.025, 12), matDarkMetal, -w * 0.46, 0, 0);
          addPart(g, cylX(r * 0.78, r * 0.78, 0.025, 12), matDarkMetal, w * 0.46, 0, 0);
        } else {
          // Elbow / Flange / Cross Fitting
          addPart(g, cylX(r, r, w * 0.6, 10), matTankBlue, -w * 0.20, 0, 0);
          addPart(g, cylY(r, r, d * 0.6, 10), matTankBlue, 0, d * 0.20, 0);
          addPart(g, new THREE.SphereGeometry(r * 1.15, 10, 8), matTankBlue, 0, 0, 0);
        }
      } else if (s.includes('FLOW_CONTROLLER') || s.includes('FLOWCONTROLLER') || s.includes('AIR_CONTROLLER') || s.includes('PRESSURE_CONTROLLER') || s.includes('VAV')) {
        // VAV Terminal Unit / Flow Controller: plenum box + round inlet spigot + DDC controller box
        w = w || 0.70; d = d || 0.45; h = h || 0.35;
        addPart(g, unitBox, matStainless, 0.06, 0, 0, w * 0.74, d * 0.88, h);
        addPart(g, cylX(Math.min(d, h) * 0.34, Math.min(d, h) * 0.34, w * 0.28, 12), matPanelGray, -w * 0.38, 0, 0);
        addPart(g, unitBox, matTankBlue, 0.04, d * 0.48, 0, w * 0.26, d * 0.14, h * 0.56);
      } else if (s.includes('CHILLER') || s.includes('COOLING_TOWER') || s.includes('AHU') || s.includes('BOILER') || s.includes('HEAT_EXCHANGER') || s.includes('SOLAR') || s.includes('TRANSFORMER') || s.includes('GENERATOR') || s.includes('ENERGYCONVERSION') || s.includes('ENERGY_CONVERSION')) {
        w = w || 1.6; d = d || 1.0; h = h || 1.4;
        if (s.includes('SOLAR') || s.includes('PV')) {
          addPart(g, unitBox, matDarkMetal, -w * 0.35, 0, -h * 0.25, 0.06, d * 0.7, h * 0.5);
          addPart(g, unitBox, matDarkMetal, w * 0.35, 0, -h * 0.25, 0.06, d * 0.7, h * 0.5);
          addRotPart(g, unitBox, matTankBlue, 0, 0, h * 0.15, 0.32, 0, 0, w, d * 0.95, 0.05);
          addRotPart(g, unitBox, matChrome, 0, 0, h * 0.15, 0.32, 0, 0, w * 1.02, 0.03, 0.06);
        } else if (s.includes('COOLING_TOWER')) {
          addPart(g, unitBox, matPanelGray, 0, 0, -h * 0.38, w, d, h * 0.22);
          addPart(g, unitBox, matDarkMetal, 0, 0, 0, w * 0.94, d * 0.94, h * 0.56);
          addPart(g, cylZ(Math.min(w, d) * 0.36, Math.min(w, d) * 0.42, h * 0.24, 14), matPlasticWhite, 0, 0, h * 0.38);
        } else if (s.includes('BOILER') || s.includes('HEAT_EXCHANGER')) {
          const r = Math.min(d, h) * 0.36;
          addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.42, w * 0.85, d * 0.75, h * 0.14);
          addPart(g, cylX(r, r, w * 0.88, 14), matSafetyRed, 0, 0, -h * 0.02);
          addPart(g, cylZ(r * 0.32, r * 0.32, h * 0.30, 10), matStainless, -w * 0.25, 0, h * 0.35);
          addPart(g, unitBox, matPanelGray, w * 0.44, 0, -h * 0.02, w * 0.14, d * 0.5, h * 0.45);
        } else if (s.includes('TRANSFORMER') || s.includes('GENERATOR')) {
          addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.44, w, d, h * 0.10);
          addPart(g, unitBox, matSteel, 0, 0, -h * 0.04, w * 0.86, d * 0.78, h * 0.68);
          [-0.25, 0, 0.25].forEach(function (fx) {
            addPart(g, cylZ(0.035, 0.045, h * 0.22, 8), matCeramic, fx * w, 0, h * 0.39);
          });
        } else if (s.includes('AHU')) {
          // Modular Air Handling Unit with section doors & duct collars
          addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.45, w, d, h * 0.08);
          addPart(g, unitBox, matPanelGray, 0, 0, h * 0.04, w * 0.98, d * 0.96, h * 0.88);
          [-0.32, 0, 0.32].forEach(function (fx) {
            addPart(g, unitBox, matPlasticWhite, fx * w, d * 0.49, h * 0.04, w * 0.26, 0.02, h * 0.72);
            addPart(g, unitBox, matDarkMetal, fx * w + w * 0.08, d * 0.505, h * 0.04, 0.025, 0.02, 0.08);
          });
          addPart(g, unitBox, matStainless, w * 0.52, 0, h * 0.06, 0.08, d * 0.55, h * 0.52);
        } else {
          // Chiller Skid: steel base + twin evaporator barrels + V-condenser & top axial fans
          addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.45, w, d, h * 0.08);
          addPart(g, cylX(d * 0.16, d * 0.16, w * 0.78, 12), matTankBlue, 0, -d * 0.18, -h * 0.22);
          addPart(g, cylX(d * 0.16, d * 0.16, w * 0.78, 12), matSteel, 0, d * 0.18, -h * 0.22);
          addPart(g, unitBox, matPanelGray, 0, 0, h * 0.12, w * 0.92, d * 0.88, h * 0.42);
          [-0.26, 0.26].forEach(function (fx) {
            addPart(g, cylZ(Math.min(w * 0.20, d * 0.34), Math.min(w * 0.20, d * 0.34), h * 0.14, 12), matDarkMetal, fx * w, 0, h * 0.40);
          });
        }
      } else if (s.includes('OUTLET') || s.includes('SOCKET') || s.includes('เต้ารับ') || s.includes('เต้าเสียบ')) {
        const gangs = Math.max(1, Math.min(4, Number(optsExtra.gangs || (s.includes('DUPLEX') ? 2 : 1))));
        w = w || 0.12; d = d || 0.04; h = h || 0.075;
        const rotWall = w < d;
        const fw = rotWall ? d : w;
        const fd = rotWall ? w : d;
        const fg = rotWall ? new THREE.Group() : g;
        addPart(fg, unitBox, matPlasticWhite, 0, 0, 0, fw, fd, h);
        const modW = (fw * 0.80) / gangs;
        const startX = -fw * 0.40 + modW * 0.5;
        for (let i = 0; i < gangs; i++) {
          const sx = startX + i * modW;
          addPart(fg, unitBox, matPanelGray, sx, fd * 0.505, 0, modW * 0.82, 0.006, h * 0.56);
          addPart(fg, unitBox, matDarkMetal, sx - modW * 0.14, fd * 0.512, h * 0.06, modW * 0.09, 0.005, h * 0.14);
          addPart(fg, unitBox, matDarkMetal, sx + modW * 0.14, fd * 0.512, h * 0.06, modW * 0.09, 0.005, h * 0.14);
          addPart(fg, unitBox, matDarkMetal, sx, fd * 0.512, -h * 0.12, modW * 0.09, 0.005, h * 0.10);
        }
        if (rotWall) { fg.rotation.z = -Math.PI / 2; g.add(fg); }
      } else if (s.includes('SWITCH') || s.includes('ONE_WAY') || s.includes('TWO_WAY') || s.includes('DIMMER') || s.includes('สวิต')) {
        const gangs = Math.max(1, Math.min(4, Number(optsExtra.gangs || 1)));
        w = w || 0.075; d = d || 0.04; h = h || 0.12;
        const rotWall = w < d;
        const fw = rotWall ? d : w;
        const fd = rotWall ? w : d;
        const fg = rotWall ? new THREE.Group() : g;
        addPart(fg, unitBox, matPlasticWhite, 0, 0, 0, fw, fd, h);
        const useVertical = h >= fw;
        if (useVertical) {
          const gangH = (h * 0.72) / gangs;
          const startZ = -h * 0.36 + gangH * 0.5;
          for (let i = 0; i < gangs; i++) {
            addPart(fg, unitBox, matPanelGray, 0, fd * 0.52, startZ + i * gangH, fw * 0.62, 0.014, gangH * 0.80);
          }
        } else {
          const gangW = (fw * 0.72) / gangs;
          const startX = -fw * 0.36 + gangW * 0.5;
          for (let i = 0; i < gangs; i++) {
            addPart(fg, unitBox, matPanelGray, startX + i * gangW, fd * 0.52, 0, gangW * 0.80, 0.014, h * 0.62);
          }
        }
        if (rotWall) { fg.rotation.z = -Math.PI / 2; g.add(fg); }
      } else if (s.includes('DISTRIBUTION_BOARD') || s.includes('DISTRIBUTIONBOARD') || s.includes('CONSUMER') || s.includes('PANEL') || s.includes('ตู้ไฟ')) {
        w = w || 0.38; d = d || 0.12; h = h || 0.28;
        const rotWall = w < d;
        const fw = rotWall ? d : w;
        const fd = rotWall ? w : d;
        const fg = rotWall ? new THREE.Group() : g;
        addPart(fg, unitBox, matPlasticWhite, 0, -fd * 0.08, 0, fw, fd * 0.84, h);
        addPart(fg, unitBox, matPanelGray, 0, fd * 0.44, 0, fw * 0.92, fd * 0.12, h * 0.88);
        addPart(fg, unitBox, matDarkMetal, 0, fd * 0.505, h * 0.05, fw * 0.65, 0.008, h * 0.36);
        addPart(fg, unitBox, matChrome, fw * 0.38, fd * 0.51, 0, 0.018, 0.015, 0.045);
        if (rotWall) { fg.rotation.z = -Math.PI / 2; g.add(fg); }
      } else if (s.includes('INLINE_FAN') || s.includes('DUCT_FAN') || s.includes('BLOWER') || s.includes('FLOWMOVING') || s.includes('FLOW_MOVING')) {
        // Inline Duct Fan / Centrifugal Flow Moving Device
        w = w || 0.45; d = d || 0.32; h = h || 0.32;
        const r = Math.min(d, h) * 0.42;
        addPart(g, cylX(r, r, w * 0.82, 12), matStainless, 0, 0, 0);
        addPart(g, cylX(r * 1.12, r * 1.12, 0.025, 12), matDarkMetal, -w * 0.42, 0, 0);
        addPart(g, cylX(r * 1.12, r * 1.12, 0.025, 12), matDarkMetal, w * 0.42, 0, 0);
        addPart(g, unitBox, matTankBlue, 0, 0, r + 0.03, w * 0.24, d * 0.32, 0.06);
      } else if (s.includes('FAN') || s.includes('EXHAUST') || s.includes('พัดลม')) {
        w = w || 0.30; d = d || 0.14; h = h || 0.30;
        const rotWall = w < d;
        const fw = rotWall ? d : w;
        const fd = rotWall ? w : d;
        const fg = rotWall ? new THREE.Group() : g;
        addPart(fg, unitBox, matPlasticWhite, 0, -fd * 0.1, 0, fw, fd * 0.8, h);
        const shroudR = Math.min(fw, h) * 0.38;
        addPart(fg, cylY(shroudR, shroudR, 0.03, 14), matPanelGray, 0, fd * 0.36, 0);
        addPart(fg, cylY(shroudR * 0.28, shroudR * 0.28, 0.04, 10), matDarkMetal, 0, fd * 0.40, 0);
        addPart(fg, unitBox, matDarkMetal, 0, fd * 0.38, 0, shroudR * 1.65, 0.01, shroudR * 0.22);
        addPart(fg, unitBox, matDarkMetal, 0, fd * 0.38, 0, shroudR * 0.22, 0.01, shroudR * 1.65);
        if (rotWall) { fg.rotation.z = -Math.PI / 2; g.add(fg); }
      } else if (s.includes('ELEC') && s.includes('METER') || s.includes('KWH') || s.includes('มิเตอร์ไฟ')) {
        w = w || 0.16; d = d || 0.12; h = h || 0.24;
        addPart(g, unitBox, matDarkMetal, 0, -d * 0.38, 0, w, d * 0.24, h);
        addPart(g, unitBox, matPlasticWhite, 0, d * 0.08, h * 0.08, w * 0.86, d * 0.68, h * 0.72);
        addPart(g, unitBox, matDarkMetal, 0, d * 0.43, h * 0.14, w * 0.58, 0.01, h * 0.24);
        addPart(g, unitBox, matPanelGray, 0, d * 0.02, -h * 0.36, w * 0.68, d * 0.42, h * 0.20);
      } else if (s.includes('FLOWMETER') || s.includes('WATER_METER') || s.includes('WTR-METER') || s.includes('METER') || s.includes('มิเตอร์น้ำ')) {
        w = w || 0.22; d = d || 0.12; h = h || 0.14;
        addPart(g, cylX(h * 0.20, h * 0.20, w, 10), matBrass, 0, 0, -h * 0.10);
        addPart(g, cylZ(d * 0.42, d * 0.44, h * 0.55, 12), matBrass, 0, 0, h * 0.06);
        addPart(g, cylZ(d * 0.38, d * 0.38, h * 0.18, 12), matTankBlue, 0, 0, h * 0.38);
      } else if (s.includes('MANHOLE') || s.includes('CHAMBER') || s.includes('CATCH_BASIN') || s.includes('DRAIN-MH') || s.includes('INSPECTIONPIT') || s.includes('SUMP') || s.includes('TRENCH') || s.includes('บ่อพัก')) {
        w = w || 0.60; d = d || 0.60; h = h || 0.80;
        const wallT = Math.min(0.08, Math.min(w, d) * 0.12);
        const lidH = Math.min(0.06, h * 0.08);
        const bodyH = h - lidH;
        addPart(g, unitBox, matConcrete, 0, 0, -h * 0.5 + wallT * 0.5, w, d, wallT);
        addPart(g, unitBox, matConcrete, -w * 0.5 + wallT * 0.5, 0, -lidH * 0.5, wallT, d, bodyH);
        addPart(g, unitBox, matConcrete, w * 0.5 - wallT * 0.5, 0, -lidH * 0.5, wallT, d, bodyH);
        addPart(g, unitBox, matConcrete, 0, -d * 0.5 + wallT * 0.5, -lidH * 0.5, w - wallT * 2, wallT, bodyH);
        addPart(g, unitBox, matConcrete, 0, d * 0.5 - wallT * 0.5, -lidH * 0.5, w - wallT * 2, wallT, bodyH);
        addPart(g, unitBox, matPanelGray, 0, 0, h * 0.5 - lidH * 0.5, w * 0.96, d * 0.96, lidH);
        addPart(g, unitBox, matDarkMetal, -w * 0.25, 0, h * 0.5 + 0.002, 0.06, 0.02, 0.008);
        addPart(g, unitBox, matDarkMetal, w * 0.25, 0, h * 0.5 + 0.002, 0.06, 0.02, 0.008);
      } else if (s.includes('PUMP') || s.includes('COMPRESSOR') || s.includes('ปั๊ม')) {
        w = w || 0.38; d = d || 0.34; h = h || 0.36;
        addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.45, w * 0.92, d * 0.88, h * 0.08);
        const tankR = Math.min(d * 0.28, h * 0.28);
        addPart(g, cylX(tankR, tankR, w * 0.68, 12), matTankBlue, 0, -d * 0.12, -h * 0.14);
        const motR = tankR * 0.85;
        addPart(g, cylX(motR, motR, w * 0.56, 12), matPanelGray, -w * 0.06, d * 0.18, -h * 0.06);
        addPart(g, unitBox, matDarkMetal, w * 0.28, d * 0.18, -h * 0.04, w * 0.18, d * 0.28, h * 0.36);
        addPart(g, unitBox, matPlasticWhite, w * 0.12, 0, h * 0.24, w * 0.26, d * 0.24, h * 0.22);
        addPart(g, cylZ(0.02, 0.02, 0.08, 8), matChrome, w * 0.40, d * 0.18, -h * 0.02);
        addPart(g, cylZ(0.02, 0.02, 0.08, 8), matChrome, w * 0.28, d * 0.18, h * 0.22);
      } else {
        // Framed MEP equipment enclosure with status bezel & top collar
        const mw = w || 0.4, md = d || 0.4, mh = h || 0.4;
        addPart(g, unitBox, matPanelGray, 0, 0, 0, mw, md, mh);
        addPart(g, unitBox, matDarkMetal, 0, md * 0.505, mh * 0.15, mw * 0.55, 0.012, mh * 0.35);
        addPart(g, cylZ(Math.min(mw, md) * 0.16, Math.min(mw, md) * 0.16, 0.04, 8), matChrome, 0, 0, mh * 0.5 + 0.02);
      }

      return wrapUpAxis(g);
    }

    // -------------------------------------------------------------------------
    // 5. Linear MEP Builders (Rain Gutter, Pipe, Duct, Cable Carrier)
    // -------------------------------------------------------------------------
    function createRainGutter(points, extra) {
      const optsExtra = extra || {};
      const g = new THREE.Group();
      if (!points || points.length < 2) return wrapUpAxis(g);

      const gw = Math.max(0.06, Number(optsExtra.width || optsExtra.diameter || 0.40));
      const gh = Math.max(0.05, Number(optsExtra.depth || optsExtra.height || Math.min(0.12, gw * 0.30)));
      const wallT = Math.max(0.006, gw * 0.06);
      const matGutter = new THREE.MeshStandardMaterial({
        color: optsExtra.color ? new THREE.Color(optsExtra.color) : 0x94a3b8,
        roughness: 0.35,
        metalness: 0.55
      });

      forEachSegment(points, function (segGrp, len, p0, p1, i, segCount) {
        addPart(segGrp, unitBox, matGutter, 0, 0, -gh * 0.5 + wallT * 0.5, len, gw, wallT);
        addPart(segGrp, unitBox, matGutter, 0, -gw * 0.5 + wallT * 0.5, 0, len, wallT, gh);
        addPart(segGrp, unitBox, matGutter, 0, gw * 0.5 - wallT * 0.5, 0, len, wallT, gh);
        if (i === 0 && !optsExtra.open_start) {
          addPart(segGrp, unitBox, matGutter, -len * 0.5 + wallT * 0.5, 0, 0, wallT, gw, gh);
        }
        if (i === segCount - 1 && !optsExtra.open_end) {
          addPart(segGrp, unitBox, matGutter, len * 0.5 - wallT * 0.5, 0, 0, wallT, gw, gh);
        }
        const bracketCount = Math.max(1, Math.floor(len / 0.90));
        for (let b = 1; b <= bracketCount; b++) {
          const bx = -len * 0.5 + (len * b) / (bracketCount + 1);
          addPart(segGrp, unitBox, matDarkMetal, bx, 0, -gh * 0.5 - 0.008, 0.025, gw * 1.08, 0.014);
        }
        g.add(segGrp);
      });

      return wrapUpAxis(g);
    }

    function createPipeRun(points, extra) {
      const optsExtra = extra || {};
      const pts = points || [];
      const g = new THREE.Group();
      if (pts.length < 2) return wrapUpAxis(g);

      const diam = Math.max(0.012, Number(optsExtra.diameter || 0.05));
      const r = diam * 0.5;
      const sys = String(optsExtra.system_type || '').toUpperCase();
      let defaultColor = 0x0284c7;
      if (sys === 'SOIL') defaultColor = 0x78716c;
      else if (sys === 'WASTE') defaultColor = 0x64748b;
      else if (sys === 'DRAINAGE') defaultColor = 0x0d9488;
      else if (sys === 'REFRIGERANT') defaultColor = 0xd97706;
      else if (sys === 'HOT_WATER') defaultColor = 0xdc2626;

      const matPipe = new THREE.MeshStandardMaterial({
        color: optsExtra.color ? new THREE.Color(optsExtra.color) : defaultColor,
        roughness: 0.4,
        metalness: sys === 'REFRIGERANT' ? 0.35 : 0.1
      });

      const yAxis = new THREE.Vector3(0, 1, 0);
      for (let i = 0; i < pts.length - 1; i++) {
        const p0 = new THREE.Vector3(pts[i][0], pts[i][1], pts[i][2]);
        const p1 = new THREE.Vector3(pts[i + 1][0], pts[i + 1][1], pts[i + 1][2]);
        const dir = new THREE.Vector3().subVectors(p1, p0);
        const len = dir.length();
        if (len < 1e-4) continue;

        const mid = new THREE.Vector3().addVectors(p0, p1).multiplyScalar(0.5);
        const cylGeom = new THREE.CylinderGeometry(r, r, len, 8);
        const mesh = new THREE.Mesh(cylGeom, matPipe);
        mesh.position.copy(mid);
        mesh.quaternion.setFromUnitVectors(yAxis, dir.clone().normalize());
        if (showEdges) {
          mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(cylGeom), matEdge));
        }
        g.add(mesh);

        if (i > 0) {
          const jointGeom = new THREE.SphereGeometry(r * 1.24, 8, 6);
          const joint = new THREE.Mesh(jointGeom, matPipe);
          joint.position.copy(p0);
          g.add(joint);
        }
      }

      return wrapUpAxis(g);
    }

    function createDuctRun(points, extra) {
      const optsExtra = extra || {};
      const g = new THREE.Group();
      if (!points || points.length < 2) return wrapUpAxis(g);

      const dw = Math.max(0.08, Number(optsExtra.width || 0.25));
      const dh = Math.max(0.08, Number(optsExtra.height || 0.20));
      const isRound = Boolean(optsExtra.round || optsExtra.diameter);
      const sys = String(optsExtra.system_type || '').toUpperCase();
      let ductColor = 0xcbd5e1;
      if (sys.includes('EXHAUST')) ductColor = 0x94a3b8;
      else if (sys.includes('RETURN')) ductColor = 0x64748b;
      else if (sys.includes('FRESH')) ductColor = 0x38bdf8;
      const matDuct = new THREE.MeshStandardMaterial({
        color: optsExtra.color ? new THREE.Color(optsExtra.color) : ductColor,
        roughness: 0.35,
        metalness: 0.65
      });

      forEachSegment(points, function (segGrp, len, p0, p1, i) {
        if (isRound) {
          const r = Math.max(0.04, Number(optsExtra.diameter || dw) * 0.5);
          addPart(segGrp, cylX(r, r, len, 12), matDuct, 0, 0, 0);
          addPart(segGrp, cylX(r * 1.12, r * 1.12, 0.025, 12), matDarkMetal, -len * 0.5 + 0.015, 0, 0);
          addPart(segGrp, cylX(r * 1.12, r * 1.12, 0.025, 12), matDarkMetal, len * 0.5 - 0.015, 0, 0);
        } else {
          addPart(segGrp, unitBox, matDuct, 0, 0, 0, len, dw, dh);
          addPart(segGrp, unitBox, matDarkMetal, -len * 0.5 + 0.015, 0, 0, 0.025, dw * 1.08, dh * 1.08);
          addPart(segGrp, unitBox, matDarkMetal, len * 0.5 - 0.015, 0, 0, 0.025, dw * 1.08, dh * 1.08);
        }
        g.add(segGrp);
        if (i > 0) {
          addPart(g, unitBox, matDarkMetal, p0.x, p0.y, p0.z, dw * 1.12, dw * 1.12, dh * 1.06);
        }
      });

      return wrapUpAxis(g);
    }

    function createCableCarrierRun(points, extra) {
      const optsExtra = extra || {};
      const g = new THREE.Group();
      if (!points || points.length < 2) return wrapUpAxis(g);

      const diam = Math.max(0.02, Number(optsExtra.diameter || optsExtra.width || 0.04));
      const sys = String(optsExtra.system_type || '').toUpperCase();
      let trayColor = 0xf97316;
      if (sys === 'LIGHTING') trayColor = 0xeab308;
      else if (sys === 'MAIN_FEEDER') trayColor = 0xef4444;
      else if (sys === 'COMMUNICATION') trayColor = 0x06b6d4;
      else if (sys === 'SOLAR') trayColor = 0x10b981;
      const matCarrier = new THREE.MeshStandardMaterial({
        color: optsExtra.color ? new THREE.Color(optsExtra.color) : trayColor,
        roughness: 0.4,
        metalness: 0.45
      });

      if (diam >= 0.12) {
        // Cable Tray / Ladder Rack: side rails + cross rungs
        const th = Math.max(0.04, diam * 0.25);
        forEachSegment(points, function (segGrp, len, p0, p1, i) {
          addPart(segGrp, unitBox, matCarrier, 0, -diam * 0.5 + 0.01, 0, len, 0.02, th);
          addPart(segGrp, unitBox, matCarrier, 0, diam * 0.5 - 0.01, 0, len, 0.02, th);
          const rungs = Math.max(2, Math.floor(len / 0.35));
          for (let r = 0; r <= rungs; r++) {
            const rx = -len * 0.48 + (r / rungs) * (len * 0.96);
            addPart(segGrp, unitBox, matDarkMetal, rx, 0, -th * 0.38, 0.02, diam * 0.96, 0.012);
          }
          g.add(segGrp);
          if (i > 0) addPart(g, unitBox, matDarkMetal, p0.x, p0.y, p0.z, diam * 1.05, diam * 1.05, th * 1.1);
        });
        return wrapUpAxis(g);
      }

      // Narrow EMT/PVC Conduit with coupling sleeves & junction boxes at bends
      forEachSegment(points, function (segGrp, len, p0, p1, i) {
        const r = diam * 0.5;
        addPart(segGrp, cylX(r, r, len, 8), matCarrier, 0, 0, 0);
        const couplings = Math.floor(len / 2.0);
        for (let c = 1; c <= couplings; c++) {
          const cx = -len * 0.5 + (len * c) / (couplings + 1);
          addPart(segGrp, cylX(r * 1.35, r * 1.35, 0.04, 8), matDarkMetal, cx, 0, 0);
        }
        g.add(segGrp);
        if (i > 0) {
          addPart(g, unitBox, matPanelGray, p0.x, p0.y, p0.z, diam * 2.2, diam * 2.2, diam * 1.6);
        }
      });

      return wrapUpAxis(g);
    }

    // -------------------------------------------------------------------------
    // 6. IFC4.3 Civil Infrastructure Builders (Linear & Element-based)
    // -------------------------------------------------------------------------
    function createRoadRun(points, extra) {
      const ex = extra || {};
      const g = new THREE.Group();
      if (!points || points.length < 2) return wrapUpAxis(g);
      const rw = Math.max(1.5, Number(ex.road_width || ex.width || 6.0));
      const thick = Math.max(0.05, Number(ex.thickness || 0.15));

      forEachSegment(points, function (segGrp, len) {
        // Subbase, base, and dark asphalt surface
        addPart(segGrp, unitBox, matSoilTop, 0, 0, -thick * 0.70, len, rw * 1.08, thick * 0.55);
        addPart(segGrp, unitBox, matConcreteDark, 0, 0, -thick * 0.30, len, rw * 1.04, thick * 0.35);
        addPart(segGrp, unitBox, matAsphalt, 0, 0, -thick * 0.06, len, rw, thick * 0.24);
        // Raised edge kerbs
        addPart(segGrp, unitBox, matConcrete, 0, -rw * 0.5 - 0.08, 0.04, len, 0.16, 0.14);
        addPart(segGrp, unitBox, matConcrete, 0, rw * 0.5 + 0.08, 0.04, len, 0.16, 0.14);
        // Solid edge lines + dashed centerline
        addPart(segGrp, unitBox, matWhiteLine, 0, -rw * 0.44, 0.065, len, 0.10, 0.01);
        addPart(segGrp, unitBox, matWhiteLine, 0, rw * 0.44, 0.065, len, 0.10, 0.01);
        const dashes = Math.max(1, Math.floor(len / 4.0));
        for (let i = 0; i < dashes; i++) {
          const dx = -len * 0.5 + (i + 0.5) * (len / dashes);
          addPart(segGrp, unitBox, matSafetyYellow, dx, 0, 0.065, Math.min(2.0, (len / dashes) * 0.5), 0.12, 0.01);
        }
        g.add(segGrp);
      });

      return wrapUpAxis(g);
    }

    function createKerbRun(points, extra) {
      const ex = extra || {};
      const g = new THREE.Group();
      if (!points || points.length < 2) return wrapUpAxis(g);
      const kw = Math.max(0.08, Number(ex.width || 0.15));
      const kh = Math.max(0.10, Number(ex.height || 0.30));

      forEachSegment(points, function (segGrp, len) {
        const curbGeom = makeTrapezoidX(len, kw, kw * 0.72, kh);
        addPart(segGrp, curbGeom, matConcrete, 0, 0, kh * 0.5);
        const joints = Math.floor(len / 2.0);
        for (let j = 1; j <= joints; j++) {
          const jx = -len * 0.5 + (j * len) / (joints + 1);
          addPart(segGrp, unitBox, matDarkMetal, jx, 0, kh * 0.5, 0.015, kw * 0.98, kh * 1.01);
        }
        g.add(segGrp);
      });

      return wrapUpAxis(g);
    }

    function createRailwayTrack(points, extra) {
      const ex = extra || {};
      const g = new THREE.Group();
      if (!points || points.length < 2) return wrapUpAxis(g);
      const gauge = Math.max(0.60, Number(ex.track_gauge || ex.gauge || 1.435));
      const singleRail = Boolean(ex.single_rail);

      forEachSegment(points, function (segGrp, len) {
        if (singleRail) {
          addPart(segGrp, unitBox, matSteel, 0, 0, 0.02, len, 0.14, 0.03);
          addPart(segGrp, unitBox, matSteel, 0, 0, 0.08, len, 0.025, 0.10);
          addPart(segGrp, unitBox, matChrome, 0, 0, 0.14, len, 0.07, 0.04);
        } else {
          // Ballast prism + concrete sleepers + twin steel I-rails
          const ballastGeom = makeTrapezoidX(len, gauge + 1.5, gauge + 0.9, 0.28);
          addPart(segGrp, ballastGeom, matBallast, 0, 0, -0.14);
          const sleeperCount = Math.max(2, Math.floor(len / 0.65));
          for (let sIdx = 0; sIdx < sleeperCount; sIdx++) {
            const sx = -len * 0.5 + (sIdx + 0.5) * (len / sleeperCount);
            addPart(segGrp, unitBox, matConcrete, sx, 0, 0.04, 0.24, gauge + 0.90, 0.18);
          }
          [-gauge * 0.5, gauge * 0.5].forEach(function (ry) {
            addPart(segGrp, unitBox, matSteel, 0, ry, 0.145, len, 0.13, 0.025);
            addPart(segGrp, unitBox, matSteel, 0, ry, 0.20, len, 0.022, 0.09);
            addPart(segGrp, unitBox, matChrome, 0, ry, 0.255, len, 0.068, 0.035);
          });
        }
        g.add(segGrp);
      });

      return wrapUpAxis(g);
    }

    function createGuardrailRun(points, extra) {
      const ex = extra || {};
      const g = new THREE.Group();
      if (!points || points.length < 2) return wrapUpAxis(g);
      const gh = Math.max(0.45, Number(ex.height || 0.78));
      const gw = Math.max(0.10, Number(ex.width || 0.20));

      forEachSegment(points, function (segGrp, len) {
        // W-beam corrugated steel guardrail + posts + yellow reflectors
        addPart(segGrp, unitBox, matStainless, 0, 0, gh * 0.68, len, gw * 0.35, 0.28);
        addPart(segGrp, unitBox, matDarkMetal, 0, gw * 0.16, gh * 0.68, len, 0.02, 0.08);
        const posts = Math.max(2, Math.floor(len / 2.0) + 1);
        for (let p = 0; p < posts; p++) {
          const px = -len * 0.5 + (p / Math.max(1, posts - 1)) * len;
          addPart(segGrp, unitBox, matSteel, px, -gw * 0.25, gh * 0.45, 0.10, 0.10, gh * 0.90);
          addPart(segGrp, unitBox, matSafetyYellow, px, gw * 0.22, gh * 0.76, 0.05, 0.02, 0.05);
        }
        g.add(segGrp);
      });

      return wrapUpAxis(g);
    }

    function createAlignmentRun(points, extra) {
      const ex = extra || {};
      const g = new THREE.Group();
      if (!points || points.length < 2) return wrapUpAxis(g);
      const isCant = String(ex.predefined_type || '').toUpperCase().includes('CANT');

      forEachSegment(points, function (segGrp, len) {
        // Centerline ribbon + station chainage tick posts
        addPart(segGrp, unitBox, matSafetyYellow, 0, 0, 0.02, len, 0.18, 0.04);
        if (isCant) {
          addRotPart(segGrp, unitBox, matTankBlue, 0, 0, 0.06, 0.08, 0, 0, len, 1.4, 0.03);
        }
        const ticks = Math.max(2, Math.floor(len / 15.0) + 1);
        for (let t = 0; t < ticks; t++) {
          const tx = -len * 0.5 + (t / Math.max(1, ticks - 1)) * len;
          addPart(segGrp, cylZ(0.03, 0.03, 0.75, 6), matSafetyRed, tx, 0, 0.38);
          addPart(segGrp, unitBox, matWhiteLine, tx, 0, 0.78, 0.04, 0.32, 0.18);
        }
        g.add(segGrp);
      });

      return wrapUpAxis(g);
    }

    function createCivil(subtype, w, d, h, extra) {
      w = w || 1.0;
      d = d || 1.0;
      h = h || 0.5;
      const ex = extra || {};
      const s = resolveSubtypeText(subtype, ex);
      const g = new THREE.Group();

      if (s.includes('BEARING') || s.includes('ELASTOMERIC') || s.includes('POT') || s.includes('ROLLER') || s.includes('SPHERICAL')) {
        // Bridge Bearing: top/bottom masonry steel plates + laminated elastomeric pad / steel pot / roller
        const plateH = Math.max(0.02, h * 0.18);
        addPart(g, unitBox, matSteel, 0, 0, -h * 0.5 + plateH * 0.5, w, d, plateH);
        addPart(g, unitBox, matSteel, 0, 0, h * 0.5 - plateH * 0.5, w * 0.94, d * 0.94, plateH);
        if (s.includes('POT') || s.includes('SPHERICAL')) {
          const r = Math.min(w, d) * 0.38;
          addPart(g, cylZ(r, r, h - plateH * 2, 14), matDarkMetal, 0, 0, 0);
          addPart(g, cylZ(r * 0.82, r * 0.82, (h - plateH * 2) * 0.35, 14), matChrome, 0, 0, h * 0.14);
        } else if (s.includes('ROLLER')) {
          const r = Math.min(d * 0.32, (h - plateH * 2) * 0.48);
          addPart(g, cylY(r, r, w * 0.85, 12), matChrome, 0, 0, 0);
        } else {
          // Laminated Elastomeric Pad (alternating rubber & steel shim bands)
          const coreH = h - plateH * 2;
          addPart(g, unitBox, matRubber, 0, 0, 0, w * 0.86, d * 0.86, coreH);
          [-0.22, 0.0, 0.22].forEach(function (f) {
            addPart(g, unitBox, matPanelGray, 0, 0, f * coreH, w * 0.89, d * 0.89, Math.max(0.008, coreH * 0.08));
          });
        }
        [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (b) {
          addPart(g, cylZ(0.018, 0.018, h * 0.25, 6), matChrome, b[0] * w * 0.38, b[1] * d * 0.38, -h * 0.5 + plateH);
        });
      } else if (s.includes('BOLLARD') || s.includes('CLEAT')) {
        // Quayside Mooring Bollard (TEE / STAGHORN / DOUBLE_BITT) or Cleat
        const plateH = Math.min(0.06, h * 0.12);
        addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.5 + plateH * 0.5, w, d, plateH);
        const boltCount = Number(ex.anchor_bolts_count || 4);
        const bolts = boltCount >= 6 ? [[-1, -1], [0, -1], [1, -1], [-1, 1], [0, 1], [1, 1]] : [[-1, -1], [1, -1], [-1, 1], [1, 1]];
        bolts.forEach(function (b) {
          addPart(g, cylZ(0.022, 0.022, plateH * 1.4, 6), matChrome, b[0] * w * 0.36, b[1] * d * 0.36, -h * 0.5 + plateH * 0.85);
        });
        if (s.includes('CLEAT')) {
          addPart(g, cylZ(w * 0.12, w * 0.14, h * 0.45, 8), matSteel, -w * 0.18, 0, -h * 0.18);
          addPart(g, cylZ(w * 0.12, w * 0.14, h * 0.45, 8), matSteel, w * 0.18, 0, -h * 0.18);
          addPart(g, cylX(d * 0.16, d * 0.16, w * 0.92, 10), matDarkMetal, 0, 0, h * 0.12);
        } else {
          const rShaft = Math.min(w, d) * 0.24;
          addPart(g, cylZ(rShaft * 0.92, rShaft * 1.15, h * 0.68, 12), matSteel, 0, 0, -h * 0.5 + plateH + h * 0.34);
          addPart(g, cylX(rShaft * 0.88, rShaft * 0.88, Math.max(w * 0.85, rShaft * 3.4), 10), matDarkMetal, 0, 0, h * 0.30);
          if (s.includes('STAG') || s.includes('DOUBLE')) {
            addPart(g, cylY(rShaft * 0.65, rShaft * 0.65, Math.max(d * 0.75, rShaft * 2.6), 8), matDarkMetal, 0, 0, h * 0.30);
          }
        }
      } else if (s.includes('FENDER') || s.includes('BUMPER') || s.includes('MOORING')) {
        // Marine Arch / Cone / Cylindrical Rubber Fender with UHMW-PE frontal impact panel
        addPart(g, unitBox, matSteel, 0, -d * 0.44, 0, w * 0.96, d * 0.12, h * 0.96);
        if (s.includes('CYL') || s.includes('CONE') || s.includes('CELL')) {
          addPart(g, cylY(Math.min(w, h) * 0.38, Math.min(w, h) * 0.46, d * 0.70, 12), matRubber, 0, -d * 0.04, 0);
        } else {
          // Arch fender legs + crown
          addPart(g, unitBox, matRubber, -w * 0.34, -d * 0.06, 0, w * 0.22, d * 0.68, h * 0.92);
          addPart(g, unitBox, matRubber, w * 0.34, -d * 0.06, 0, w * 0.22, d * 0.68, h * 0.92);
          addPart(g, unitBox, matRubber, 0, d * 0.22, 0, w * 0.90, d * 0.22, h * 0.92);
        }
        if (ex.frontal_panel !== false) {
          addPart(g, unitBox, matSafetyYellow, 0, d * 0.42, 0, w * 0.96, d * 0.14, h);
        }
      } else if (s.includes('NAVAID') || s.includes('BUOY') || s.includes('BEACON') || s.includes('LIGHTHOUSE') || s.includes('NAVIGATION')) {
        // Marine Navigation Buoy / Beacon Tower with glowing signal lantern
        const r = Math.min(w, d) * 0.48;
        const lc = String(ex.light_color || (ex.dimensions && ex.dimensions.light_color) || '').toUpperCase();
        let lanternMat = matSafetyGreen;
        if (lc === 'RED') lanternMat = matSafetyRed;
        else if (lc === 'YELLOW') lanternMat = matSafetyYellow;
        else if (lc === 'WHITE') lanternMat = matWarmGlow;
        // Buoy hull float + lattice tower + topmark + beacon lantern
        addPart(g, cylZ(r, r * 0.85, h * 0.24, 12), lanternMat, 0, 0, -h * 0.38);
        addPart(g, cylZ(r * 0.28, r * 0.62, h * 0.56, 8), matSteel, 0, 0, 0);
        addPart(g, cylZ(r * 0.34, r * 0.34, h * 0.05, 10), matDarkMetal, 0, 0, h * 0.30);
        addPart(g, cylZ(r * 0.20, r * 0.22, h * 0.14, 10), lanternMat, 0, 0, h * 0.41);
      } else if (s.includes('CULVERT') || s.includes('DRAINAGE_CHANNEL')) {
        // Multi-Cell Reinforced Concrete Box Culvert
        const cells = Math.max(1, Number((ex.dimensions && ex.dimensions.cell_count) || ex.cell_count || 1));
        const len = Math.max(w, Number((ex.dimensions && ex.dimensions.length) || 2.0));
        const wt = Math.max(0.12, Math.min(d * 0.12, 0.30));
        const st = wt;
        addPart(g, unitBox, matConcrete, 0, 0, -h * 0.5 + st * 0.5, len, d, st);
        addPart(g, unitBox, matConcrete, 0, 0, h * 0.5 - st * 0.5, len, d, st);
        const wallH = h - st * 2;
        for (let c = 0; c <= cells; c++) {
          const wy = -d * 0.5 + wt * 0.5 + (c / cells) * (d - wt);
          addPart(g, unitBox, matConcreteDark, 0, wy, 0, len, wt, wallH);
        }
        // Headwall wing collars at ends
        addPart(g, unitBox, matConcreteDark, -len * 0.5 + 0.08, 0, h * 0.5 + 0.08, 0.16, d * 1.06, 0.16);
        addPart(g, unitBox, matConcreteDark, len * 0.5 - 0.08, 0, h * 0.5 + 0.08, 0.16, d * 1.06, 0.16);
      } else if (s.includes('CRASHCUSHION') || s.includes('IMPACTPROTECTION') || s.includes('GUARDRAIL')) {
        if (s.includes('GUARDRAIL')) {
          return createGuardrailRun([[-w * 0.5, 0, -h * 0.5], [w * 0.5, 0, -h * 0.5]], { width: d, height: h });
        }
        // Stepped yellow/black highway crash cushion attenuator
        const bays = 4;
        const bw = w / bays;
        for (let i = 0; i < bays; i++) {
          const frac = 0.55 + 0.45 * (i / (bays - 1));
          const bMat = i % 2 === 0 ? matSafetyYellow : matRubber;
          addPart(g, unitBox, bMat, -w * 0.5 + (i + 0.5) * bw, 0, 0, bw * 0.92, d * frac, h);
        }
        addPart(g, unitBox, matSteel, 0, 0, -h * 0.46, w, d * 1.04, 0.08);
      } else if (s.includes('SLEEPER')) {
        // Prestressed Concrete Railway Sleeper + 2 rail seat pads + 4 Pandrol clips
        const sGeom = makeTrapezoidX(d, w, w * 0.82, h);
        addPart(g, sGeom, matConcrete, 0, 0, 0);
        [-w * 0.30, w * 0.30].forEach(function (rx) {
          addPart(g, unitBox, matDarkMetal, rx, 0, h * 0.52, 0.18, d * 0.85, 0.02);
        });
      } else if (s.includes('RAILWAY') || s.includes('TRACK') || /\bRAIL\b/.test(s)) {
        return createRailwayTrack([[-w * 0.5, 0, -h * 0.5], [w * 0.5, 0, -h * 0.5]], {
          track_gauge: ex.track_gauge || ex.gauge || Math.min(d * 0.65, 1.435)
        });
      } else if (s.includes('KERB') || s.includes('CURB')) {
        return createKerbRun([[-w * 0.5, 0, -h * 0.5], [w * 0.5, 0, -h * 0.5]], { width: d, height: h });
      } else if (s.includes('PAVEMENT') || s.includes('ROADWAY') || s.includes('ROAD') || s.includes('SIDEWALK') || s.includes('SHOULDER') || s.includes('MEDIAN') || s.includes('CARRIAGEWAY') || s.includes('HIGHWAY') || s.includes('PARKING')) {
        if (s.includes('SIDEWALK') || s.includes('MEDIAN') || s.includes('ISLAND')) {
          addPart(g, unitBox, matConcrete, 0, 0, 0, w, d, h);
          addPart(g, unitBox, matSafetyYellow, 0, d * 0.36, h * 0.505, w * 0.96, Math.min(0.30, d * 0.18), 0.015);
        } else if (s.includes('PAVEMENT')) {
          addPart(g, unitBox, matSoilTop, 0, 0, -h * 0.32, w, d, h * 0.36);
          addPart(g, unitBox, matConcreteDark, 0, 0, 0, w, d, h * 0.32);
          addPart(g, unitBox, s.includes('RIGID') ? matConcrete : matAsphalt, 0, 0, h * 0.34, w, d, h * 0.32);
        } else {
          return createRoadRun([[-w * 0.5, 0, 0], [w * 0.5, 0, 0]], { road_width: d, thickness: h });
        }
      } else if (s.includes('BRIDGE') || s.includes('SUPERSTRUCTURE') || s.includes('SUBSTRUCTURE') || s.includes('ABUTMENT') || s.includes('PIER') || s.includes('DECK')) {
        if (s.includes('PIER') || s.includes('SUBSTRUCTURE')) {
          // Bridge Pier Stem + Hammerhead Pier Cap + Bearing Pedestals
          const shaftH = h * 0.72;
          const capH = h * 0.22;
          if (s.includes('CYL')) {
            addPart(g, cylZ(Math.min(w, d) * 0.45, Math.min(w, d) * 0.48, shaftH, 14), matConcreteDark, 0, 0, -h * 0.5 + shaftH * 0.5);
          } else {
            addPart(g, unitBox, matConcreteDark, 0, 0, -h * 0.5 + shaftH * 0.5, w * 0.72, d * 0.65, shaftH);
          }
          addPart(g, unitBox, matConcrete, 0, 0, -h * 0.5 + shaftH + capH * 0.5, w, d * 1.15, capH);
          addPart(g, unitBox, matSteel, -w * 0.28, 0, h * 0.5 - 0.03, w * 0.22, d * 0.55, 0.06);
          addPart(g, unitBox, matSteel, w * 0.28, 0, h * 0.5 - 0.03, w * 0.22, d * 0.55, 0.06);
        } else if (s.includes('ABUTMENT')) {
          // Abutment breast wall + bridge seat + wing walls
          addPart(g, unitBox, matConcreteDark, 0, 0, -h * 0.15, w, d * 0.75, h * 0.70);
          addPart(g, unitBox, matConcrete, 0, d * 0.18, h * 0.35, w, d * 0.38, h * 0.30);
          addPart(g, unitBox, matConcreteDark, -w * 0.46, -d * 0.1, h * 0.15, w * 0.08, d, h * 0.60);
          addPart(g, unitBox, matConcreteDark, w * 0.46, -d * 0.1, h * 0.15, w * 0.08, d, h * 0.60);
        } else {
          // Bridge Superstructure Deck + Parapet Crash Barriers + Longitudinal Girders
          const deckH = Math.max(0.20, h * 0.35);
          const girderH = Math.max(0.20, h * 0.65);
          addPart(g, unitBox, matConcrete, 0, 0, h * 0.5 - deckH * 0.5, w, d, deckH);
          addPart(g, unitBox, matConcreteDark, 0, -d * 0.47, h * 0.5 + 0.38, w, 0.24, 0.76);
          addPart(g, unitBox, matConcreteDark, 0, d * 0.47, h * 0.5 + 0.38, w, 0.24, 0.76);
          const girders = Math.max(2, Math.min(5, Math.round(d / 2.6)));
          for (let i = 0; i < girders; i++) {
            const gy = -d * 0.38 + (i / Math.max(1, girders - 1)) * (d * 0.76);
            addPart(g, unitBox, matSteel, 0, gy, h * 0.5 - deckH - girderH * 0.5, w * 0.98, 0.32, girderH);
          }
        }
      } else if (s.includes('BREAKWATER') || s.includes('REVETMENT')) {
        // Trapezoidal Rubble-Mound Breakwater + Concrete Crown Wall
        const crestW = Number((ex.dimensions && ex.dimensions.crest_width) || d * 0.45);
        const bwGeom = makeTrapezoidX(w, d, crestW, h * 0.88);
        addPart(g, bwGeom, matBallast, 0, 0, -h * 0.06);
        addPart(g, unitBox, matConcrete, 0, 0, h * 0.44, w, crestW * 0.68, h * 0.14);
      } else if (s.includes('SEAWALL') || s.includes('GROYNE')) {
        // Stepped Seawall + Wave-Return Parapet
        const crestW = Number((ex.dimensions && ex.dimensions.crest_width) || d * 0.45);
        const swGeom = makeTrapezoidX(w, d, crestW, h * 0.85);
        addPart(g, swGeom, matConcreteDark, 0, 0, -h * 0.07);
        addPart(g, unitBox, matConcrete, 0, -crestW * 0.25, h * 0.42, w, crestW * 0.45, h * 0.22);
      } else if (s.includes('LOCK') || s.includes('CANAL') || s.includes('DRYDOCK') || s.includes('SLIPWAY')) {
        // U-channel Concrete Lock / Drydock Chamber
        const wallT = Math.max(0.4, d * 0.12);
        const floorT = Math.max(0.4, h * 0.18);
        addPart(g, unitBox, matConcrete, 0, 0, -h * 0.5 + floorT * 0.5, w, d, floorT);
        addPart(g, unitBox, matConcreteDark, 0, -d * 0.5 + wallT * 0.5, floorT * 0.5, w, wallT, h - floorT);
        addPart(g, unitBox, matConcreteDark, 0, d * 0.5 - wallT * 0.5, floorT * 0.5, w, wallT, h - floorT);
      } else if (s.includes('MARINE') || s.includes('PORT') || s.includes('BERTH') || s.includes('QUAY') || s.includes('JETTY')) {
        // Quay / Jetty Concrete Deck + Coping Beam + Pile Stubs + Bollards
        addPart(g, unitBox, matConcrete, 0, 0, h * 0.25, w, d, h * 0.50);
        addPart(g, unitBox, matConcreteDark, 0, -d * 0.46, h * 0.54, w, d * 0.08, h * 0.25);
        const piles = Math.max(2, Math.min(6, Math.round(w / 6.0)));
        for (let i = 0; i < piles; i++) {
          const px = -w * 0.40 + (i / Math.max(1, piles - 1)) * (w * 0.80);
          addPart(g, cylZ(0.28, 0.28, h * 0.6, 8), matSteel, px, -d * 0.35, -h * 0.25);
          addPart(g, cylZ(0.28, 0.28, h * 0.6, 8), matSteel, px, d * 0.35, -h * 0.25);
          addPart(g, cylZ(0.14, 0.14, 0.28, 8), matDarkMetal, px, -d * 0.46, h * 0.78);
        }
      } else if (s.includes('RETAINING') || s.includes('CANTILEVER')) {
        // Cantilever L-Wall Retaining Structure (base heel/toe + tapered stem + weep holes)
        const baseH = Math.max(0.20, h * 0.15);
        const stemT = Math.max(0.20, d * 0.18);
        addPart(g, unitBox, matConcreteDark, 0, 0, -h * 0.5 + baseH * 0.5, w, d, baseH);
        const stemGeom = makeTrapezoidX(w, stemT * 1.35, stemT * 0.78, h - baseH);
        addPart(g, stemGeom, matConcrete, 0, -d * 0.15, baseH * 0.5);
      } else if (s.includes('GABION')) {
        // Wire-Mesh Gabion Basket with rock-fill blocks & cage ribs
        addPart(g, unitBox, matBallast, 0, 0, 0, w * 0.96, d * 0.96, h * 0.96);
        const cells = Math.max(2, Math.min(6, Math.round(w / 1.0)));
        for (let c = 0; c <= cells; c++) {
          const cx = -w * 0.5 + (c / cells) * w;
          addPart(g, unitBox, matChrome, cx, 0, 0, 0.025, d, h);
        }
        addPart(g, unitBox, matChrome, 0, 0, h * 0.49, w, d, 0.02);
      } else if (s.includes('SOIL_NAIL')) {
        // Shotcrete Facing + Grid of Steel Soil Nail Bearing Plates
        addPart(g, unitBox, matConcrete, 0, 0, 0, w, d, h);
        const nx = Math.max(2, Math.min(5, Math.round(w / 1.5)));
        const nz = Math.max(2, Math.min(4, Math.round(h / 1.2)));
        for (let ix = 0; ix < nx; ix++) {
          for (let iz = 0; iz < nz; iz++) {
            const px = -w * 0.38 + (ix / Math.max(1, nx - 1)) * (w * 0.76);
            const pz = -h * 0.35 + (iz / Math.max(1, nz - 1)) * (h * 0.70);
            addPart(g, unitBox, matSafetyRed, px, d * 0.52, pz, 0.18, 0.04, 0.18);
          }
        }
      } else if (s.includes('EARTHWORKS_CUT') || s.includes('CUT') || s.includes('EXCAV')) {
        // Stepped / Benched Excavation Cut Prism
        addPart(g, unitBox, matSoilTop, 0, 0, h * 0.25, w, d, h * 0.48);
        addPart(g, unitBox, matSoilMid, 0, 0, -h * 0.25, w * 0.82, d * 0.82, h * 0.50);
      } else if (s.includes('EARTHWORKS') || s.includes('FILL') || s.includes('EMBANKMENT')) {
        // Trapezoidal Sloped Embankment Fill with compacted lifts
        const embGeom = makeTrapezoidX(w, d, d * 0.68, h);
        addPart(g, embGeom, matSoilMid, 0, 0, 0);
        addPart(g, unitBox, matSoilTop, 0, 0, h * 0.46, w, d * 0.68, h * 0.08);
      } else if (s.includes('STRATUM') || s.includes('GEOTECH') || s.includes('SOIL')) {
        // Layered Geotechnical Soil/Rock Strata
        addPart(g, unitBox, matSoil, 0, 0, -h * 0.33, w, d, h * 0.34);
        addPart(g, unitBox, matSoilMid, 0, 0, 0, w, d, h * 0.34);
        addPart(g, unitBox, matSoilTop, 0, 0, h * 0.33, w, d, h * 0.34);
      } else if (s.includes('ALIGNMENT')) {
        return createAlignmentRun([[-w * 0.5, 0, 0], [w * 0.5, 0, 0]], ex);
      } else {
        // Generic Civil Infrastructure Element (layered base + coping)
        addPart(g, unitBox, matConcreteDark, 0, 0, -h * 0.25, w, d, h * 0.50);
        addPart(g, unitBox, matConcrete, 0, 0, h * 0.25, w * 0.94, d * 0.94, h * 0.50);
      }

      return wrapUpAxis(g);
    }

    // -------------------------------------------------------------------------
    // 7. Unified Class Dispatcher (Every Ifc* class in src/debim/schema.py)
    // -------------------------------------------------------------------------
    function createForClass(ifcClass, subtype, w, d, h, extra) {
      const cls = String(ifcClass || '').trim();
      const ex = extra || {};
      const st = resolveSubtypeText(subtype || cls, ex);

      if (cls === 'IfcSanitaryTerminal' || cls === 'IfcWasteTerminal') {
        return createSanitary(st, w, d, h, ex);
      }
      if (cls === 'IfcFurniture' || cls === 'IfcFurnishingElement') {
        return createFurniture(st, w, d, h, ex);
      }
      if (cls === 'IfcChimney' || cls === 'IfcDiscreteAccessory') {
        return createArchitectural(st || cls, w, d, h, ex);
      }
      if (cls === 'IfcDistributionPort') {
        return createDistributionPort(ex.flow_direction, ex.nominal_diameter || w, ex);
      }
      if (
        cls === 'IfcLightFixture' || cls === 'IfcAirTerminal' || cls === 'IfcDamper' ||
        cls === 'IfcFlowController' || cls === 'IfcFlowMovingDevice' || cls === 'IfcEnergyConversionDevice' ||
        cls === 'IfcUnitaryEquipment' || cls === 'IfcOutlet' || cls === 'IfcSwitchingDevice' ||
        cls === 'IfcDistributionBoard' || cls === 'IfcElectricDistributionBoard' ||
        cls === 'IfcDistributionChamberElement' || cls === 'IfcDistributionChamber' ||
        cls === 'IfcValve' || cls === 'IfcPipeFitting' || cls === 'IfcFlowFitting' ||
        cls === 'IfcFan' || cls === 'IfcTank' || cls === 'IfcPump' || cls === 'IfcFlowMeter' || cls === 'IfcFlowStorageDevice'
      ) {
        return createMEP(st || cls, w, d, h, ex);
      }
      if (
        cls === 'IfcRoad' || cls === 'IfcRoadPart' || cls === 'IfcPavement' || cls === 'IfcKerb' ||
        cls === 'IfcBridge' || cls === 'IfcBridgePart' || cls === 'IfcBearing' ||
        cls === 'IfcRailway' || cls === 'IfcRailwayPart' || cls === 'IfcTrackElement' ||
        cls === 'IfcMarineFacility' || cls === 'IfcMarinePart' || cls === 'IfcMooringDevice' ||
        cls === 'IfcNavigationElement' || cls === 'IfcImpactProtectionDevice' ||
        cls === 'IfcDistributionFlowElement' || cls === 'IfcRetainingWall' ||
        cls === 'IfcEarthworksElement' || cls === 'IfcEarthworksCut' || cls === 'IfcEarthworksFill' ||
        cls === 'IfcGeotechnicalStratum' || cls === 'IfcSoil' || cls === 'IfcFacilityPart' ||
        cls === 'IfcAlignment' || cls === 'IfcAlignmentHorizontal' || cls === 'IfcAlignmentVertical' || cls === 'IfcAlignmentCant'
      ) {
        return createCivil(st || cls, w, d, h, ex);
      }
      if (cls === 'IfcPipeSegment') {
        const pts = ex.points || [[-w * 0.5, 0, 0], [w * 0.5, 0, 0]];
        return st.includes('GUTTER') ? createRainGutter(pts, ex) : createPipeRun(pts, ex);
      }
      if (cls === 'IfcDuctSegment') {
        const pts = ex.points || [[-w * 0.5, 0, 0], [w * 0.5, 0, 0]];
        return createDuctRun(pts, { width: d || 0.25, height: h || 0.20, system_type: ex.system_type, color: ex.color });
      }
      if (cls === 'IfcCableCarrierSegment') {
        const pts = ex.points || [[-w * 0.5, 0, 0], [w * 0.5, 0, 0]];
        return createCableCarrierRun(pts, { diameter: ex.nominal_diameter || d || 0.04, system_type: ex.system_type, color: ex.color });
      }
      if (cls === 'IfcDoor') {
        return createDoorHardware(w, d, h, ex);
      }
      if (cls === 'IfcWindow') {
        return createWindowHardware(w, d, h, ex);
      }

      // Proxy / CustomElement / BuiltSystem / Structural fallback: inspect keywords
      if (/(WATER_CLOSET|CLOSET|TOILET|LAVATORY|BASIN|SINK|SHOWER|BIDET|URINAL|BATHTUB|FLOOR_DRAIN|GREASE_TRAP|ROOFDRAIN|ชักโครก|ล้างจาน|อ่าง)/i.test(st)) {
        return createSanitary(st, w, d, h, ex);
      }
      if (/(TABLE|DESK|CHAIR|BED|SOFA|COUCH|FRIDGE|REFRIG|WARDROBE|CLOSET|CABINET|SHELF|BOOKCASE|CREDENZA|COUNTER|ISLAND|VANITY|TV_STAND|BENCH|STOOL|โต๊ะ|เก้าอี้|เตียง|โซฟา|ตู้)/i.test(st)) {
        return createFurniture(st, w, d, h, ex);
      }
      if (/(CHIMNEY|ANCHORBOLT|BASE_PLATE|GUSSET|BRACKET)/i.test(st)) {
        return createArchitectural(st, w, d, h, ex);
      }
      if (/(AC_|CONDENSER|OUTLET|SOCKET|SWITCH|DISTRIBUTION_BOARD|CONSUMER|FAN|METER|MANHOLE|CATCH_BASIN|PUMP|SEPTIC|TANK|LIGHT|DOWNLIGHT|LED_TUBE|PENDANT|SCONCE|FLOODLIGHT|DIFFUSER|GRILLE|LOUVRE|DAMPER|VALVE|VAV|CHILLER|AHU|BOILER|SOLAR|TRANSFORMER|ELBOW|TEE|REDUCER)/i.test(st)) {
        return createMEP(st, w, d, h, ex);
      }
      if (/(ROAD|PAVEMENT|KERB|BRIDGE|BEARING|RAIL|SLEEPER|MARINE|QUAY|BERTH|BREAKWATER|SEAWALL|DRYDOCK|BOLLARD|CLEAT|FENDER|BUOY|BEACON|CULVERT|GABION|RETAINING|EARTHWORKS|STRATUM|SOIL|GUARDRAIL|CRASHCUSHION|ALIGNMENT)/i.test(st)) {
        return createCivil(st, w, d, h, ex);
      }

      // Clean chamfered structural/proxy block instead of raw unframed box
      const g = new THREE.Group();
      const fw = w || 0.5, fd = d || 0.5, fh = h || 0.5;
      addPart(g, unitBox, matPanelGray, 0, 0, 0, fw, fd, fh * 0.88);
      addPart(g, unitBox, matDarkMetal, 0, 0, fh * 0.46, fw * 0.94, fd * 0.94, fh * 0.08);
      addPart(g, unitBox, matDarkMetal, 0, 0, -fh * 0.46, fw * 0.94, fd * 0.94, fh * 0.08);
      return wrapUpAxis(g);
    }

    return {
      createSanitary: createSanitary,
      createFurniture: createFurniture,
      createMEP: createMEP,
      createArchitectural: createArchitectural,
      createCivil: createCivil,
      createRainGutter: createRainGutter,
      createPipeRun: createPipeRun,
      createDuctRun: createDuctRun,
      createCableCarrierRun: createCableCarrierRun,
      createRailwayTrack: createRailwayTrack,
      createKerbRun: createKerbRun,
      createRoadRun: createRoadRun,
      createGuardrailRun: createGuardrailRun,
      createAlignmentRun: createAlignmentRun,
      createDistributionPort: createDistributionPort,
      createDoorHardware: createDoorHardware,
      createWindowHardware: createWindowHardware,
      createForClass: createForClass
    };
  }

  global.createDebimLowPolyFactory = createDebimLowPolyFactory;
})(typeof window !== 'undefined' ? window : globalThis);
