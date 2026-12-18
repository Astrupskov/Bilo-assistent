"use strict";

// S4: the offline Kort25 map (OpenLayers, vendored) with the car's GPS position.
// Tiles are read straight out of the stored package file (one tar in OPFS) through the tile list made at import;
// nothing is loaded from the network (T4).
// S5: the 3 nearest map objects and the last intersection or turn are marked. The map is always north up
// (product owner, 2026-12-18).

(function (root) {
  const DOT_SURE = "#1565c0";
  const DOT_UNSURE = "#8a8a8a";
  const EXTRA_ZOOM = 0.5;       // one step closer than level 0 (1.25 m/px shown at 0.625 m/px)

  const OBJ_COLOUR = "#c2185b";

  let registered = false;

  function objectStyle(n, sure) {
    const colour = sure ? OBJ_COLOUR : DOT_UNSURE;
    return new ol.style.Style({
      image: new ol.style.Circle({
        radius: 11, fill: new ol.style.Fill({ color: colour }), stroke: new ol.style.Stroke({ color: "#fff", width: 2 }),
      }),
      text: new ol.style.Text({ text: String(n), fill: new ol.style.Fill({ color: "#fff" }), font: "bold 13px sans-serif" }),
    });
  }

  function lineStyle(sure) {
    return new ol.style.Style({
      stroke: new ol.style.Stroke({ color: sure ? OBJ_COLOUR : DOT_UNSURE, width: 2, lineDash: [6, 5] }),
    });
  }

  function eventStyle() {
    return new ol.style.Style({
      image: new ol.style.RegularShape({
        points: 4, radius: 11, radius2: 0, angle: Math.PI / 4,
        stroke: new ol.style.Stroke({ color: "#e65100", width: 4 }),
      }),
    });
  }

  function register() {
    if (registered) return;
    proj4.defs("EPSG:25832", PKG.UTM32N);
    ol.proj.proj4.register(proj4);
    registered = true;
  }

  function styles(sure) {
    const colour = sure ? DOT_SURE : DOT_UNSURE;
    return {
      circle: new ol.style.Style({
        fill: new ol.style.Fill({ color: sure ? "rgba(21,101,192,0.15)" : "rgba(120,120,120,0.18)" }),
        stroke: new ol.style.Stroke({ color: colour, width: 1.5 }),
      }),
      dot: new ol.style.Style({
        image: new ol.style.Circle({
          radius: 9,
          fill: new ol.style.Fill({ color: colour }),
          stroke: new ol.style.Stroke({ color: "#ffffff", width: 3 }),
        }),
      }),
    };
  }

  // target: the map element. pkg: checked manifest (pkglib.checkManifest). index: {tiles: {key: [offset, size]}}.
  // file: the stored package (a File from OPFS). onFollowChange(following) is called when follow mode changes.
  function create(target, pkg, index, file, onFollowChange) {
    register();
    const projection = ol.proj.get("EPSG:25832");
    const grid = PKG.tileGrid(pkg);
    const tileGrid = new ol.tilegrid.TileGrid({
      origin: grid.origin, resolutions: grid.resolutions, tileSize: grid.tileSize,
    });

    const source = new ol.source.TileImage({
      projection, tileGrid, transition: 0, interpolate: false,
      // OpenLayers counts tile rows down from a top-left origin, as the S1 grid does: x = col, y = row.
      tileUrlFunction(coord) {
        const level = grid.levels[coord[0]];
        const key = PKG.tileKey(level, coord[1], coord[2]);
        return Object.prototype.hasOwnProperty.call(index.tiles, key) ? key : undefined;
      },
      tileLoadFunction(tile, key) {
        const img = tile.getImage();
        const [offset, size] = index.tiles[key];
        const url = URL.createObjectURL(file.slice(offset, offset + size, "image/png"));
        const done = () => URL.revokeObjectURL(url);
        img.addEventListener("load", done, { once: true });
        img.addEventListener("error", done, { once: true });
        img.src = url;
      },
    });

    const [minx, miny, maxx, maxy] = pkg.area;
    const margin = 2000;
    const resolutions = grid.resolutions.concat([grid.resolutions[grid.resolutions.length - 1] * EXTRA_ZOOM]);
    const view = new ol.View({
      projection,
      resolutions,
      constrainResolution: true,
      constrainOnlyCenter: true,   // the centre stays near the area; every level can be shown, even for a small area
      extent: [minx - margin, miny - margin, maxx + margin, maxy + margin],
      center: [(minx + maxx) / 2, (miny + maxy) / 2],
      resolution: grid.resolutions[Math.max(0, grid.resolutions.length - 2)],
    });

    const accuracy = new ol.Feature();
    const dot = new ol.Feature();
    const position = new ol.layer.Vector({ source: new ol.source.Vector({ features: [accuracy, dot] }) });
    // The driven track while a tour is recorded (product owner, 2026-12-18): a line that grows behind the car.
    const trackLine = new ol.Feature();
    trackLine.setStyle(new ol.style.Style({
      stroke: new ol.style.Stroke({ color: "rgba(21, 101, 192, 0.75)", width: 5, lineCap: "round", lineJoin: "round" }),
    }));
    const trackLayer = new ol.layer.Vector({ source: new ol.source.Vector({ features: [trackLine] }) });
    const marks = new ol.source.Vector();
    const marksLayer = new ol.layer.Vector({ source: marks });

    const map = new ol.Map({
      target,
      layers: [new ol.layer.Tile({ source, preload: 1 }), trackLayer, marksLayer, position],
      view,
      // The north arrow shows only when the map is turned; it never turns the map back by itself (S5).
      controls: ol.control.defaults.defaults({ attribution: false, rotate: false }),
      // North is always up: two fingers do not turn the map (product owner, 2026-12-18).
      interactions: ol.interaction.defaults.defaults({ altShiftDragRotate: false, pinchRotate: false }),
    });

    target.__map = map;      // read by tools/s4_browser_check.js only
    const follow = new PKG.Follow();
    let last = null;


    function setFollowing() {
      if (onFollowChange) onFollowChange(follow.following);
    }

    function centreOnCar() {
      if (last && follow.following) view.setCenter(last.xy);
    }

    // Any touch, drag or wheel on the map counts as moving it by hand.
    const touched = () => {
      const was = follow.following;
      follow.touched(Date.now());
      if (was) setFollowing();
    };
    map.on("pointerdrag", touched);
    map.getViewport().addEventListener("wheel", touched, { passive: true });
    map.getViewport().addEventListener("touchstart", (e) => { if (e.touches.length > 1) touched(); }, { passive: true });

    const ticker = setInterval(() => {
      if (follow.tick(Date.now())) {
        centreOnCar();
        setFollowing();
      }
    }, 1000);

    return {
      map,
      // xy in EPSG:25832, accuracy in metres, sure: the reading is fresh and accurate (T9).
      showPosition(xy, accuracyM, sure) {
        last = { xy };
        const s = styles(sure);
        dot.setGeometry(new ol.geom.Point(xy));
        dot.setStyle(s.dot);
        accuracy.setGeometry(new ol.geom.Circle(xy, Math.max(accuracyM, 1)));
        accuracy.setStyle(s.circle);
        centreOnCar();
      },
      // S5. m: {objects: [{at}], event: {xy} | null}; sure: the GPS reading is fresh and accurate.
      showMeasures(m, sure) {
        marks.clear();
        if (!last) return;
        const features = [];
        (m.objects || []).forEach((o, k) => {
          const line = new ol.Feature(new ol.geom.LineString([last.xy, o.at]));
          line.setStyle(lineStyle(sure));
          const ring = new ol.Feature(new ol.geom.Point(o.at));
          ring.setStyle(objectStyle(k + 1, sure));
          features.push(line, ring);
        });
        if (m.event) {
          const cross = new ol.Feature(new ol.geom.Point(m.event.xy));
          cross.setStyle(eventStyle());
          features.push(cross);
        }
        marks.addFeatures(features);
      },
      // Grid degrees, or null while the direction is not known.
      // xys: the recorded positions in EPSG:25832, oldest first; an empty list removes the line.
      showTrack(xys) {
        trackLine.setGeometry(xys.length > 1 ? new ol.geom.LineString(xys) : undefined);
      },
      markUnsure() {
        dot.setStyle(styles(false).dot);
        accuracy.setStyle(styles(false).circle);
      },
      followCar() {
        follow.resume();
        centreOnCar();
        setFollowing();
      },
      isFollowing() {
        return follow.following;
      },
      destroy() {
        clearInterval(ticker);
        map.setTarget(null);
      },
    };
  }

  root.BiloMap = { create };
})(typeof self !== "undefined" ? self : this);
