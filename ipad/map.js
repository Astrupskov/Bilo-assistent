"use strict";

// S4: the offline Kort25 map (OpenLayers, vendored) with the car's GPS position.
// Tiles are read straight out of the stored package file (one tar in OPFS) through the tile list made at import;
// nothing is loaded from the network (T4).
// S5: the 3 nearest map objects and the last intersection or turn are marked. The map is always north up
// (product owner, 2026-12-18).
// S9: the counter, the junctions ahead and each map thing's direction and distance are written beside their marks.

(function (root) {
  const DOT_SURE = "#1565c0";
  const DOT_UNSURE = "#8a8a8a";

  const OBJ_COLOUR = "#c2185b";

  let registered = false;

  const RING_PX = 16;

  const EVENT_COLOUR = "#e65100";
  const JUNCTION_COLOUR = "#00695c";
  const EVENT_PX = 11;
  const JUNCTION_PX = 7;
  // S9 (product owner, 2026-12-19): text sizes, readable at arm's length in a car.
  const FONT = {
    object: "bold 20px -apple-system, system-ui, sans-serif",
    event: "bold 26px -apple-system, system-ui, sans-serif",
    junction: "bold 18px -apple-system, system-ui, sans-serif",
  };
  const LINE_PX = { object: 22, event: 28, junction: 20 };

  // A ring around the point, so the map symbol stays visible inside it (product owner, 2026-12-18).
  function objectStyle(sure) {
    const colour = sure ? OBJ_COLOUR : DOT_UNSURE;
    return [
      new ol.style.Style({
        image: new ol.style.Circle({ radius: RING_PX, stroke: new ol.style.Stroke({ color: "#fff", width: 6 }) }),
      }),
      new ol.style.Style({
        image: new ol.style.Circle({ radius: RING_PX, stroke: new ol.style.Stroke({ color: colour, width: 3 }) }),
      }),
    ];
  }

  // A thin line from the car to the ring, in the ring's colour.
  function lineStyle(sure) {
    return new ol.style.Style({ stroke: new ol.style.Stroke({ color: sure ? OBJ_COLOUR : DOT_UNSURE, width: 2 }) });
  }

  function eventStyle() {
    return new ol.style.Style({
      image: new ol.style.RegularShape({
        points: 4, radius: EVENT_PX, radius2: 0, angle: Math.PI / 4,
        stroke: new ol.style.Stroke({ color: EVENT_COLOUR, width: 4 }),
      }),
    });
  }

  // S9: a junction ahead: a small ring on the junction.
  function junctionStyle(sure) {
    return new ol.style.Style({
      image: new ol.style.Circle({
        radius: JUNCTION_PX, stroke: new ol.style.Stroke({ color: sure ? JUNCTION_COLOUR : DOT_UNSURE, width: 3 }),
        fill: new ol.style.Fill({ color: "rgba(255,255,255,0.5)" }),
      }),
    });
  }

  // S9: the text beside a mark, placed by MEASURE.placeLabels.
  function labelStyle(text, kind, colour, place) {
    return new ol.style.Style({
      text: new ol.style.Text({
        text, font: FONT[kind], offsetX: place.dx, offsetY: place.dy, textAlign: place.align, textBaseline: "middle",
        fill: new ol.style.Fill({ color: colour }), stroke: new ol.style.Stroke({ color: "#fff", width: 5 }),
        overflow: true,
      }),
    });
  }

  let measureCtx = null;
  function textWidth(text, kind) {
    if (!measureCtx) measureCtx = document.createElement("canvas").getContext("2d");
    measureCtx.font = FONT[kind];
    return Math.ceil(measureCtx.measureText(text).width) + 6;   // + the white edge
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
  // scaleRes: metres per screen point of the chosen scale (MEASURE.resolutionFor).
  // The tiles of one map (the package's own DTK25, or an S7 map type file): grid from its checked description
  // (pkglib.checkManifest or checkMapType), index {tiles: {key: [offset, size]}}, file the stored tar.
  function tileSource(projection, grid0, index, file) {
    const grid = PKG.tileGrid(grid0);
    const tileGrid = new ol.tilegrid.TileGrid({
      origin: grid.origin, resolutions: grid.resolutions, tileSize: grid.tileSize,
    });
    return new ol.source.TileImage({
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
  }

  function create(target, pkg, index, file, onFollowChange, scaleRes) {
    register();
    const projection = ol.proj.get("EPSG:25832");
    const source = tileSource(projection, pkg, index, file);
    const tiles = new ol.layer.Tile({ source, preload: 1 });

    const [minx, miny, maxx, maxy] = pkg.area;
    const margin = 2000;
    // Fixed scales only (product owner, 2026-12-18): the app sets the resolution; nothing zooms by hand.
    const view = new ol.View({
      projection,
      constrainOnlyCenter: true,   // the centre stays near the area
      extent: [minx - margin, miny - margin, maxx + margin, maxy + margin],
      center: [(minx + maxx) / 2, (miny + maxy) / 2],
      resolution: scaleRes,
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
      layers: [tiles, trackLayer, marksLayer, position],
      view,
      // The north arrow shows only when the map is turned; it never turns the map back by itself (S5).
      controls: ol.control.defaults.defaults({ attribution: false, rotate: false, zoom: false }),
      // North is always up and the scale is fixed: two fingers, the wheel and double taps neither turn nor zoom
      // the map (product owner, 2026-12-18). Dragging still moves it.
      interactions: ol.interaction.defaults.defaults({ altShiftDragRotate: false, pinchRotate: false,
        pinchZoom: false, mouseWheelZoom: false, doubleClickZoom: false, shiftDragZoom: false, keyboard: false }),
    });

    target.__map = map;      // read by tools/s4_browser_check.js only
    target.__labels = [];    // S9: the labels drawn, read by the browser checks only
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
      // S5, S9. m: {objects: [{at, text, sure}], event: {xy, text, sure} | null, junctions: [{xy, text, sure}]};
      // sure: the GPS reading is fresh and accurate. Each mark gets its text beside it, on the side away from the car.
      showMeasures(m, sure) {
        marks.clear();
        target.__labels = [];
        if (!last) return;
        const features = [];
        const res = view.getResolution();
        const ringM = RING_PX * res;
        const car = last.xy;
        const labels = [];
        const item = (xy, kind, ring, gap, text, colour, extra) => {
          labels.push(Object.assign({
            kind, xy, text, colour, ring, gap, h: LINE_PX[kind], w: textWidth(text, kind),
            x: (xy[0] - car[0]) / res, y: (car[1] - xy[1]) / res, u: MEASURE.awayFromCar(car, xy),
          }, extra || {}));
        };
        if (m.event) {
          const cross = new ol.Feature(new ol.geom.Point(m.event.xy));
          cross.setStyle(eventStyle());
          features.push(cross);
          item(m.event.xy, "event", EVENT_PX, EVENT_PX + 8, m.event.text, m.event.sure ? EVENT_COLOUR : DOT_UNSURE);
        }
        (m.objects || []).forEach((o) => {
          const d = Math.hypot(o.at[0] - car[0], o.at[1] - car[1]);
          const f = d > ringM ? (d - ringM) / d : 0;
          const end = [car[0] + f * (o.at[0] - car[0]), car[1] + f * (o.at[1] - car[1])];
          const line = new ol.Feature(new ol.geom.LineString([car, end]));
          line.setStyle(lineStyle(sure));
          const ring = new ol.Feature(new ol.geom.Point(o.at));
          ring.setStyle(objectStyle(sure));
          features.push(line, ring);
          item(o.at, "object", RING_PX, RING_PX + 8, o.text, o.sure ? OBJ_COLOUR : DOT_UNSURE, { name: o.name });
        });
        (m.junctions || []).forEach((j) => {
          const mark = new ol.Feature(new ol.geom.Point(j.xy));
          mark.setStyle(junctionStyle(j.sure));
          features.push(mark);
          item(j.xy, "junction", JUNCTION_PX, JUNCTION_PX + 6, j.text, j.sure ? JUNCTION_COLOUR : DOT_UNSURE);
        });
        const places = MEASURE.placeLabels(labels, [{ x0: -12, x1: 12, y0: -12, y1: 12 }]);   // the car's dot
        labels.forEach((l, k) => {
          if (places[k].hidden) return;
          const f = new ol.Feature(new ol.geom.Point(l.xy));
          f.setStyle(labelStyle(l.text, l.kind, l.colour, places[k]));
          features.push(f);
          target.__labels.push({ kind: l.kind, text: l.text, name: l.name, grey: l.colour === DOT_UNSURE, box: places[k].box });
        });
        marks.addFeatures(features);
      },
      // S7: show another map type (its checked description, tile index and stored file); place, scale and marks
      // stay as they are.
      setTiles(grid, tileIndex, tileFile) {
        tiles.setSource(tileSource(projection, grid, tileIndex, tileFile));
      },
      setResolution(res) {
        view.setResolution(res);
      },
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
