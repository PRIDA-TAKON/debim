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
    const matCeramic = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.25, metalness: 0.05 });
    const matChrome = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.2, metalness: 0.75 });
    const matStainless = new THREE.MeshStandardMaterial({ color: 0xd1d5db, roughness: 0.28, metalness: 0.85 });
    const matFurnWood = new THREE.MeshStandardMaterial({ color: 0xa16207, roughness: 0.7 });
    const matFabric = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.85, metalness: 0.02 });
    const matBedding = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.8, metalness: 0.02 });
    const matDarkMetal = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.45, metalness: 0.6 });
    const matPlasticWhite = new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.35, metalness: 0.05 });
    const matTankBlue = new THREE.MeshStandardMaterial({ color: 0x0284c7, roughness: 0.45, metalness: 0.1 });
    const matPanelGray = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.4, metalness: 0.4 });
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

    function cylZ(rTop, rBot, len, segs) {
      const g = new THREE.CylinderGeometry(rTop, rBot, len, segs || 8);
      g.rotateX(Math.PI / 2);
      return g;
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

    function createSanitary(subtype, w, d, h, extra) {
      w = w || 0.5;
      d = d || 0.5;
      h = h || 0.5;
      const optsExtra = extra || {};
      const ft = (subtype || '').toUpperCase();
      const g = new THREE.Group();

      if (ft.includes('WATER') || ft.includes('CLOSET') || ft.includes('WC') || ft.includes('TOILET') || ft.includes('ชักโครก')) {
        // One-Piece Skirted Toilet (720x404x675mm proportions)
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
      } else if (ft.includes('KITCHEN') || ft.includes('DISH') || ft.includes('COUNTER_SINK') || ft.includes('BOWL') || ft.includes('DRAINER') || ft.includes('ล้างจาน')) {
        // Stainless Steel Drop-in Kitchen Sink: 1-Bowl, 1-Bowl+Drainer, 2-Bowl, 2-Bowl+Drainer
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

        // Recessed basin(s) + drain strainer(s)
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

        // Optional ribbed drainer tray
        if (hasDrainer && drainerW > 0.05) {
          const dcx = drainerLeft ? usableX0 + drainerW * 0.5 : usableX1 - drainerW * 0.5;
          addPart(g, unitBox, matStainless, dcx, bcy, -h * 0.12 + rimT + 0.003, drainerW * 0.94, bd * 0.92, 0.006);
          for (let r = -2; r <= 2; r++) {
            addPart(g, unitBox, matChrome, dcx, bcy + r * (bd * 0.16), -h * 0.12 + rimT + 0.008, drainerW * 0.84, 0.012, 0.006);
          }
        }

        // Tall gooseneck faucet centered over bowls
        const tapX = (bowlsX0 + bowlsX1) * 0.5;
        const tapY = d * 0.5 - rimD * 0.8;
        const neckH = h * 0.55;
        addPart(g, cylZ(0.018, 0.022, 0.03, 8), matChrome, tapX, tapY, -h * 0.12 + rimT + 0.015);
        addPart(g, cylZ(0.011, 0.012, neckH, 8), matChrome, tapX, tapY, -h * 0.12 + rimT + neckH * 0.5);
        addPart(g, unitBox, matChrome, tapX, tapY - d * 0.14, -h * 0.12 + rimT + neckH, 0.022, d * 0.28, 0.022);
        addPart(g, cylZ(0.010, 0.010, 0.045, 8), matChrome, tapX, tapY - d * 0.27, -h * 0.12 + rimT + neckH - 0.022);
        addPart(g, unitBox, matChrome, tapX + 0.035, tapY, -h * 0.12 + rimT + 0.04, 0.055, 0.016, 0.016);
      } else if (ft.includes('BASIN') || ft.includes('LAVATORY') || ft.includes('SINK') || ft.includes('อ่าง')) {
        // Recessed Wall-Hung Washbasin with Rim, Bowl Floor, Drain & Chrome L-Faucet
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
      } else if (ft.includes('SHOWER') || ft.includes('ฝักบัว')) {
        addPart(g, cylZ(0.015, 0.015, h * 0.92, 8), matChrome, -w * 0.38, 0, -h * 0.02);
        addPart(g, unitBox, matChrome, -w * 0.36, 0, -h * 0.42, 0.08, d * 0.65, 0.08);
        addPart(g, unitBox, matChrome, -w * 0.02, 0, h * 0.44, w * 0.72, 0.03, 0.03);
        addPart(g, cylZ(Math.min(w, 0.12), Math.min(w, 0.12), 0.04, 8), matChrome, w * 0.30, 0, h * 0.40);
      } else if (ft.includes('BIDET') || ft.includes('ฉีด')) {
        addPart(g, unitBox, matChrome, -w * 0.2, 0, 0, w * 0.5, d * 0.45, h * 0.45);
        addPart(g, cylZ(0.018, 0.014, h * 0.7, 8), matChrome, w * 0.15, 0, 0);
      } else if (ft.includes('FLOOR_DRAIN') || ft.includes('FLOORTRAP') || ft.includes('FD') || ft.includes('เดรน')) {
        // Stainless / Chrome Floor Drain Grate
        addPart(g, unitBox, matStainless, 0, 0, 0, w, d, h);
        for (let i = -2; i <= 2; i++) {
          addPart(g, unitBox, matDarkMetal, 0, i * (d * 0.16), h * 0.35, w * 0.76, d * 0.06, h * 0.4);
        }
      } else {
        addPart(g, unitBox, matCeramic, 0, 0, 0, w, d, h);
      }

      return wrapUpAxis(g);
    }

    function createFurniture(subtype, w, d, h) {
      w = w || 0.8;
      d = d || 0.8;
      h = h || 0.8;
      const s = (subtype || '').toUpperCase();
      const g = new THREE.Group();

      if (s.includes('TABLE') || s.includes('DESK') || s.includes('โต๊ะ')) {
        const topT = Math.min(0.06, h * 0.12);
        const legW = Math.min(0.07, Math.min(w, d) * 0.12);
        addPart(g, unitBox, matFurnWood, 0, 0, h * 0.5 - topT * 0.5, w, d, topT);
        [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (pair) {
          addPart(g, unitBox, matFurnWood, pair[0] * (w * 0.45 - legW * 0.5), pair[1] * (d * 0.45 - legW * 0.5), -topT * 0.5, legW, legW, h - topT);
        });
      } else if (s.includes('BED') || s.includes('เตียง')) {
        // Bed: Wooden frame, mattress, duvet fold, headboard, 2 pillows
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
        // Sofa: Legs, base deck, 3 seat cushions, backrest, left/right armrests
        const legH = Math.min(0.10, h * 0.14);
        const seatH = h * 0.44;
        const armW = Math.min(0.16, Math.min(w, d) * 0.18);
        const backD = Math.min(0.20, Math.min(w, d) * 0.24);
        const isLongAlongX = w >= d;
        const legOffX = w * 0.44;
        const legOffY = d * 0.44;
        [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (pair) {
          addPart(g, unitBox, matDarkMetal, pair[0] * legOffX, pair[1] * legOffY, -h * 0.5 + legH * 0.5, 0.05, 0.05, legH);
        });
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
        // Refrigerator: Metallic body, top freezer door, bottom fridge door, vertical handles
        const doorT = Math.min(0.05, d * 0.08);
        const bodyD = d - doorT;
        addPart(g, unitBox, matStainless, 0, -doorT * 0.5, 0, w, bodyD, h);
        addPart(g, unitBox, matChrome, 0, d * 0.5 - doorT * 0.5, h * 0.28, w * 0.98, doorT, h * 0.38);
        addPart(g, unitBox, matChrome, 0, d * 0.5 - doorT * 0.5, -h * 0.19, w * 0.98, doorT, h * 0.56);
        // Handles
        addPart(g, unitBox, matDarkMetal, -w * 0.38, d * 0.5 + 0.015, h * 0.25, 0.02, 0.025, h * 0.22);
        addPart(g, unitBox, matDarkMetal, -w * 0.38, d * 0.5 + 0.015, -h * 0.12, 0.02, 0.025, h * 0.32);
      } else {
        addPart(g, unitBox, matFurnWood, 0, 0, 0, w, d, h);
      }

      return wrapUpAxis(g);
    }

    function createMEP(subtype, w, d, h, extra) {
      const optsExtra = extra || {};
      const s = (subtype || '').toUpperCase();
      const g = new THREE.Group();

      if (s.includes('SEPTIC') || s.includes('SAT') || s.includes('ถังแซท') || s.includes('ถังบำบัด')) {
        // Underground Prefabricated Septic / Anaerobic Tank (SAT / ถังแซท) — scalable by capacity_liters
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
        // Ribbed black/dark-slate PE septic tank body
        addPart(g, cylZ(r, r * 0.94, bodyH, 16), matDarkMetal, 0, 0, -tankH * 0.5 + bodyH * 0.5);
        [-0.25, 0.05, 0.30].forEach(function (f) {
          addPart(g, cylZ(r * 1.04, r * 1.04, tankH * 0.04, 16), matDarkMetal, 0, 0, -tankH * 0.5 + bodyH * (0.5 + f));
        });
        // Top dome + riser neck + flush inspection manhole cover
        addPart(g, cylZ(r * 0.45, r, domeH, 16), matDarkMetal, 0, 0, -tankH * 0.5 + bodyH + domeH * 0.5);
        addPart(g, cylZ(r * 0.40, r * 0.40, neckH, 14), matPanelGray, 0, 0, tankH * 0.5 - neckH * 0.5);
        addPart(g, cylZ(r * 0.43, r * 0.43, 0.03, 14), matChrome, 0, 0, tankH * 0.5 - 0.015);
        // Inlet (-Y/+X) and Outlet PVC pipe stubs
        addPart(g, cylZ(0.05, 0.05, 0.12, 8), matChrome, r + 0.04, 0, tankH * 0.18);
        addPart(g, cylZ(0.05, 0.05, 0.12, 8), matChrome, -r - 0.04, 0, tankH * 0.12);
      } else if (s.includes('TANK') || s.includes('ถังเก็บน้ำ')) {
        // Prefabricated Water Storage Tank — scalable by capacity_liters or capacity_m3
        const pTank = (optsExtra.properties && optsExtra.properties.Pset_TankCommon) || {};
        const capLiters = Number(optsExtra.capacity_liters || optsExtra.capacityLiters || pTank.capacity_liters || (optsExtra.capacity_m3 ? optsExtra.capacity_m3 * 1000 : 0));
        let diam = Math.min(w || 1.0, d || 1.0);
        let tankH = h || 1.5;
        if (capLiters > 0 && (!w || !h || (w === 1.0 && h === 1.5))) {
          // Derive realistic Thai PE tank dimensions from volume (H/D ~ 1.45)
          const volM3 = capLiters / 1000.0;
          diam = Math.cbrt((4.0 * volM3) / (Math.PI * 1.45));
          tankH = diam * 1.45;
        }
        const r = diam * 0.5;
        const bodyH = tankH * 0.84;
        const domeH = tankH * 0.10;
        const lidH = tankH * 0.06;
        // Main ribbed cylindrical tank body
        addPart(g, cylZ(r, r, bodyH, 16), matTankBlue, 0, 0, -tankH * 0.5 + bodyH * 0.5);
        // Structural circumferential ribs
        [-0.25, 0.0, 0.25].forEach(function (f) {
          addPart(g, cylZ(r * 1.025, r * 1.025, tankH * 0.03, 16), matTankBlue, 0, 0, -tankH * 0.5 + bodyH * (0.5 + f));
        });
        // Top shoulder cone & manhole lid
        addPart(g, cylZ(r * 0.55, r, domeH, 16), matTankBlue, 0, 0, -tankH * 0.5 + bodyH + domeH * 0.5);
        addPart(g, cylZ(r * 0.42, r * 0.44, lidH, 12), matDarkMetal, 0, 0, tankH * 0.5 - lidH * 0.5);
        // Inlet / outlet pipe stubs
        addPart(g, cylZ(0.02, 0.02, 0.08, 8), matChrome, r + 0.03, 0, -tankH * 0.38);
        addPart(g, cylZ(0.02, 0.02, 0.08, 8), matChrome, r + 0.03, 0, tankH * 0.25);
      } else if (s.includes('AC_OUTDOOR') || s.includes('CONDENSER') || s.includes('คอยร้อน')) {
        // Wall-Mounted Outdoor AC Condenser Unit
        w = w || 0.80; d = d || 0.30; h = h || 0.55;
        addPart(g, unitBox, matPlasticWhite, 0, 0, 0, w, d, h);
        // Fan grille circle on front (+Y)
        const fanR = Math.min(w * 0.28, h * 0.38);
        const grilleGeom = cylZ(fanR, fanR, 0.02, 16);
        grilleGeom.rotateX(Math.PI / 2);
        addPart(g, grilleGeom, matDarkMetal, -w * 0.14, d * 0.505, 0);
        // Side louvered intake panel
        addPart(g, unitBox, matPanelGray, w * 0.28, d * 0.502, 0, w * 0.28, 0.015, h * 0.72);
        // Wall-mount L-brackets underneath
        addPart(g, unitBox, matDarkMetal, -w * 0.32, -d * 0.05, -h * 0.5 - 0.02, 0.04, d * 0.9, 0.04);
        addPart(g, unitBox, matDarkMetal, w * 0.32, -d * 0.05, -h * 0.5 - 0.02, 0.04, d * 0.9, 0.04);
      } else if (s.includes('AC_INDOOR') || s.includes('SPLIT') || s.includes('EVAPORATOR') || s.includes('AIR_CONDITIONER') || s.includes('แอร์')) {
        // Wall-Mounted Indoor AC Unit
        w = w || 0.90; d = d || 0.22; h = h || 0.30;
        addPart(g, unitBox, matPlasticWhite, 0, 0, 0, w, d, h);
        // Front air deflector louver & dark outlet slit
        addPart(g, unitBox, matDarkMetal, 0, d * 0.46, -h * 0.32, w * 0.90, 0.025, h * 0.14);
        addPart(g, unitBox, matPanelGray, 0, d * 0.505, h * 0.12, w * 0.88, 0.01, 0.012);
        // Small status display badge
        addPart(g, unitBox, matDarkMetal, w * 0.34, d * 0.506, -h * 0.06, 0.06, 0.008, 0.025);
      } else if (s.includes('OUTLET') || s.includes('SOCKET') || s.includes('เต้ารับ') || s.includes('เต้าเสียบ')) {
        // Electrical Wall Outlet / Socket — 1 to 4 gangs
        const gangs = Math.max(1, Math.min(4, Number(optsExtra.gangs || (s.includes('DUPLEX') ? 2 : 1))));
        w = w || 0.12; d = d || 0.04; h = h || 0.075;
        addPart(g, unitBox, matPlasticWhite, 0, 0, 0, w, d, h);
        const modW = (w * 0.80) / gangs;
        const startX = -w * 0.40 + modW * 0.5;
        for (let i = 0; i < gangs; i++) {
          const sx = startX + i * modW;
          addPart(g, unitBox, matPanelGray, sx, d * 0.505, 0, modW * 0.82, 0.006, h * 0.56);
          addPart(g, unitBox, matDarkMetal, sx - modW * 0.14, d * 0.512, h * 0.06, modW * 0.09, 0.005, h * 0.14);
          addPart(g, unitBox, matDarkMetal, sx + modW * 0.14, d * 0.512, h * 0.06, modW * 0.09, 0.005, h * 0.14);
          addPart(g, unitBox, matDarkMetal, sx, d * 0.512, -h * 0.12, modW * 0.09, 0.005, h * 0.10);
        }
      } else if (s.includes('SWITCH') || s.includes('ONE_WAY') || s.includes('TWO_WAY') || s.includes('DIMMER') || s.includes('สวิต')) {
        // Electrical Wall Switch — 1 to 4 gangs
        const gangs = Math.max(1, Math.min(4, Number(optsExtra.gangs || 1)));
        w = w || 0.075; d = d || 0.04; h = h || 0.12;
        addPart(g, unitBox, matPlasticWhite, 0, 0, 0, w, d, h);
        const useVertical = h >= w;
        if (useVertical) {
          const gangH = (h * 0.72) / gangs;
          const startZ = -h * 0.36 + gangH * 0.5;
          for (let i = 0; i < gangs; i++) {
            addPart(g, unitBox, matPanelGray, 0, d * 0.52, startZ + i * gangH, w * 0.62, 0.014, gangH * 0.80);
          }
        } else {
          const gangW = (w * 0.72) / gangs;
          const startX = -w * 0.36 + gangW * 0.5;
          for (let i = 0; i < gangs; i++) {
            addPart(g, unitBox, matPanelGray, startX + i * gangW, d * 0.52, 0, gangW * 0.80, 0.014, h * 0.62);
          }
        }
      } else if (s.includes('DISTRIBUTION_BOARD') || s.includes('DISTRIBUTIONBOARD') || s.includes('CONSUMER') || s.includes('PANEL') || s.includes('ตู้ไฟ')) {
        // Small Electrical Distribution Board / Consumer Unit
        w = w || 0.38; d = d || 0.12; h = h || 0.28;
        addPart(g, unitBox, matPlasticWhite, 0, -d * 0.08, 0, w, d * 0.84, h);
        // Hinged door + tinted breaker window + latch
        addPart(g, unitBox, matPanelGray, 0, d * 0.44, 0, w * 0.92, d * 0.12, h * 0.88);
        addPart(g, unitBox, matDarkMetal, 0, d * 0.505, h * 0.05, w * 0.65, 0.008, h * 0.36);
        addPart(g, unitBox, matChrome, w * 0.38, d * 0.51, 0, 0.018, 0.015, 0.045);
      } else if (s.includes('FAN') || s.includes('EXHAUST') || s.includes('พัดลม')) {
        // Wall-Mounted Exhaust Fan
        w = w || 0.30; d = d || 0.14; h = h || 0.30;
        addPart(g, unitBox, matPlasticWhite, 0, -d * 0.1, 0, w, d * 0.8, h);
        const shroudR = Math.min(w, h) * 0.38;
        const ring = cylZ(shroudR, shroudR, 0.03, 14);
        ring.rotateX(Math.PI / 2);
        addPart(g, ring, matPanelGray, 0, d * 0.36, 0);
        const hub = cylZ(shroudR * 0.28, shroudR * 0.28, 0.04, 10);
        hub.rotateX(Math.PI / 2);
        addPart(g, hub, matDarkMetal, 0, d * 0.40, 0);
        // Cross blades
        addPart(g, unitBox, matDarkMetal, 0, d * 0.38, 0, shroudR * 1.65, 0.01, shroudR * 0.22);
        addPart(g, unitBox, matDarkMetal, 0, d * 0.38, 0, shroudR * 0.22, 0.01, shroudR * 1.65);
      } else if (s.includes('ELEC') && s.includes('METER') || s.includes('KWH') || s.includes('มิเตอร์ไฟ')) {
        // Electric kWh Meter (มิเตอร์ไฟฟ้า): mounting backplate, clear/polycarbonate cover, dial, terminal block
        w = w || 0.16; d = d || 0.12; h = h || 0.24;
        addPart(g, unitBox, matDarkMetal, 0, -d * 0.38, 0, w, d * 0.24, h);
        addPart(g, unitBox, matPlasticWhite, 0, d * 0.08, h * 0.08, w * 0.86, d * 0.68, h * 0.72);
        addPart(g, unitBox, matDarkMetal, 0, d * 0.43, h * 0.14, w * 0.58, 0.01, h * 0.24);
        addPart(g, unitBox, matPanelGray, 0, d * 0.02, -h * 0.36, w * 0.68, d * 0.42, h * 0.20);
      } else if (s.includes('FLOWMETER') || s.includes('WATER_METER') || s.includes('WTR-METER') || s.includes('METER') || s.includes('มิเตอร์น้ำ')) {
        // Water Flow Meter (มิเตอร์น้ำ): brass body, top register dial cap, inlet/outlet unions
        w = w || 0.22; d = d || 0.12; h = h || 0.14;
        const matBrass = new THREE.MeshStandardMaterial({ color: 0xb45309, roughness: 0.35, metalness: 0.75 });
        const pipeCyl = cylZ(h * 0.20, h * 0.20, w, 10);
        pipeCyl.rotateY(Math.PI / 2);
        addPart(g, pipeCyl, matBrass, 0, 0, -h * 0.10);
        addPart(g, cylZ(d * 0.42, d * 0.44, h * 0.55, 12), matBrass, 0, 0, h * 0.06);
        addPart(g, cylZ(d * 0.38, d * 0.38, h * 0.18, 12), matTankBlue, 0, 0, h * 0.38);
      } else if (s.includes('MANHOLE') || s.includes('CHAMBER') || s.includes('CATCH_BASIN') || s.includes('DRAIN-MH') || s.includes('บ่อพัก')) {
        // Scalable Concrete Manhole / Catch Basin (บ่อพักคอนกรีตปรับขนาดได้)
        w = w || 0.60; d = d || 0.60; h = h || 0.80;
        const matConc = new THREE.MeshStandardMaterial({ color: 0x9ca3af, roughness: 0.85, metalness: 0.05 });
        const wallT = Math.min(0.08, Math.min(w, d) * 0.12);
        const lidH = Math.min(0.06, h * 0.08);
        const bodyH = h - lidH;
        // Hollow concrete walls + bottom slab + top removable cover
        addPart(g, unitBox, matConc, 0, 0, -h * 0.5 + wallT * 0.5, w, d, wallT);
        addPart(g, unitBox, matConc, -w * 0.5 + wallT * 0.5, 0, -lidH * 0.5, wallT, d, bodyH);
        addPart(g, unitBox, matConc, w * 0.5 - wallT * 0.5, 0, -lidH * 0.5, wallT, d, bodyH);
        addPart(g, unitBox, matConc, 0, -d * 0.5 + wallT * 0.5, -lidH * 0.5, w - wallT * 2, wallT, bodyH);
        addPart(g, unitBox, matConc, 0, d * 0.5 - wallT * 0.5, -lidH * 0.5, w - wallT * 2, wallT, bodyH);
        addPart(g, unitBox, matPanelGray, 0, 0, h * 0.5 - lidH * 0.5, w * 0.96, d * 0.96, lidH);
        // Lifting slots on manhole lid
        addPart(g, unitBox, matDarkMetal, -w * 0.25, 0, h * 0.5 + 0.002, 0.06, 0.02, 0.008);
        addPart(g, unitBox, matDarkMetal, w * 0.25, 0, h * 0.5 + 0.002, 0.06, 0.02, 0.008);
      } else if (s.includes('PUMP') || s.includes('ปั๊ม')) {
        // Automatic Constant-Pressure Water Pump (ปั๊มน้ำอัตโนมัติ): base, cylindrical pressure tank, motor, switch
        w = w || 0.38; d = d || 0.34; h = h || 0.36;
        addPart(g, unitBox, matDarkMetal, 0, 0, -h * 0.45, w * 0.92, d * 0.88, h * 0.08);
        // Horizontal cylindrical pressure tank
        const tankR = Math.min(d * 0.28, h * 0.28);
        const tankCyl = cylZ(tankR, tankR, w * 0.68, 12);
        tankCyl.rotateY(Math.PI / 2);
        addPart(g, tankCyl, matTankBlue, 0, -d * 0.12, -h * 0.14);
        // Electric motor housing + cooling fins
        const motR = tankR * 0.85;
        const motCyl = cylZ(motR, motR, w * 0.56, 12);
        motCyl.rotateY(Math.PI / 2);
        addPart(g, motCyl, matPanelGray, -w * 0.06, d * 0.18, -h * 0.06);
        // Impeller / pump head + pressure switch on top
        addPart(g, unitBox, matDarkMetal, w * 0.28, d * 0.18, -h * 0.04, w * 0.18, d * 0.28, h * 0.36);
        addPart(g, unitBox, matPlasticWhite, w * 0.12, 0, h * 0.24, w * 0.26, d * 0.24, h * 0.22);
        // Suction / discharge pipe stubs
        addPart(g, cylZ(0.02, 0.02, 0.08, 8), matChrome, w * 0.40, d * 0.18, -h * 0.02);
        addPart(g, cylZ(0.02, 0.02, 0.08, 8), matChrome, w * 0.28, d * 0.18, h * 0.22);
      } else {
        addPart(g, unitBox, matPanelGray, 0, 0, 0, w || 0.4, d || 0.4, h || 0.4);
      }

      return wrapUpAxis(g);
    }

    function createRainGutter(points, extra) {
      const optsExtra = extra || {};
      const pts = points || [];
      const g = new THREE.Group();
      if (pts.length < 2) return wrapUpAxis(g);

      const gw = Math.max(0.06, Number(optsExtra.width || optsExtra.diameter || 0.40));
      const gh = Math.max(0.05, Number(optsExtra.depth || optsExtra.height || Math.min(0.12, gw * 0.30)));
      const wallT = Math.max(0.006, gw * 0.06);
      const matGutter = new THREE.MeshStandardMaterial({
        color: optsExtra.color ? new THREE.Color(optsExtra.color) : 0x94a3b8,
        roughness: 0.35,
        metalness: 0.55
      });

      const yAxis = new THREE.Vector3(0, 1, 0);
      for (let i = 0; i < pts.length - 1; i++) {
        const p0 = new THREE.Vector3(pts[i][0], pts[i][1], pts[i][2]);
        const p1 = new THREE.Vector3(pts[i + 1][0], pts[i + 1][1], pts[i + 1][2]);
        const dir = new THREE.Vector3().subVectors(p1, p0);
        const len = dir.length();
        if (len < 1e-4) continue;

        const segGrp = new THREE.Group();
        const mid = new THREE.Vector3().addVectors(p0, p1).multiplyScalar(0.5);
        segGrp.position.copy(mid);
        // Align local +X along segment direction in XY/3D while keeping +Z up
        const yaw = Math.atan2(dir.y, dir.x);
        const horizLen = Math.hypot(dir.x, dir.y);
        const pitch = Math.atan2(dir.z, horizLen);
        segGrp.rotation.set(0, -pitch, yaw, 'ZYX');

        // Open-top U/Box channel (bottom + left/right walls + rolled rim lips)
        addPart(segGrp, unitBox, matGutter, 0, 0, -gh * 0.5 + wallT * 0.5, len, gw, wallT);
        addPart(segGrp, unitBox, matGutter, 0, -gw * 0.5 + wallT * 0.5, 0, len, wallT, gh);
        addPart(segGrp, unitBox, matGutter, 0, gw * 0.5 - wallT * 0.5, 0, len, wallT, gh);
        // End caps at start and end (unless open_start / open_end is set for corner joins)
        if (i === 0 && !optsExtra.open_start) {
          addPart(segGrp, unitBox, matGutter, -len * 0.5 + wallT * 0.5, 0, 0, wallT, gw, gh);
        }
        if (i === pts.length - 2 && !optsExtra.open_end) {
          addPart(segGrp, unitBox, matGutter, len * 0.5 - wallT * 0.5, 0, 0, wallT, gw, gh);
        }
        // Mounting brackets every ~0.90m
        const bracketCount = Math.max(1, Math.floor(len / 0.90));
        for (let b = 1; b <= bracketCount; b++) {
          const bx = -len * 0.5 + (len * b) / (bracketCount + 1);
          addPart(segGrp, unitBox, matDarkMetal, bx, 0, -gh * 0.5 - 0.008, 0.025, gw * 1.08, 0.014);
        }
        g.add(segGrp);
      }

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

        // Add elbow/coupling fitting sphere/collar at intermediate bends
        if (i > 0) {
          const jointGeom = new THREE.SphereGeometry(r * 1.24, 8, 6);
          const joint = new THREE.Mesh(jointGeom, matPipe);
          joint.position.copy(p0);
          g.add(joint);
        }
      }

      return wrapUpAxis(g);
    }

    return {
      createSanitary: createSanitary,
      createFurniture: createFurniture,
      createMEP: createMEP,
      createRainGutter: createRainGutter,
      createPipeRun: createPipeRun
    };
  }

  global.createDebimLowPolyFactory = createDebimLowPolyFactory;
})(typeof window !== 'undefined' ? window : globalThis);
