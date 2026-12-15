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
    const matFurnWood = new THREE.MeshStandardMaterial({ color: 0xa16207, roughness: 0.7 });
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

    function createSanitary(subtype, w, d, h) {
      w = w || 0.5;
      d = d || 0.5;
      h = h || 0.5;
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
        addPart(g, unitBox, matFurnWood, 0, 0, -h * 0.325, w, d, h * 0.35);
        addPart(g, unitBox, matCeramic, 0, 0, -h * 0.01, w * 0.94, d * 0.94, h * 0.28);
        addPart(g, unitBox, matFurnWood, 0, -d * 0.46, 0, w, Math.min(0.10, d * 0.08), h * 0.95);
      } else {
        addPart(g, unitBox, matFurnWood, 0, 0, 0, w, d, h);
      }

      return wrapUpAxis(g);
    }

    return {
      createSanitary: createSanitary,
      createFurniture: createFurniture
    };
  }

  global.createDebimLowPolyFactory = createDebimLowPolyFactory;
})(typeof window !== 'undefined' ? window : globalThis);
