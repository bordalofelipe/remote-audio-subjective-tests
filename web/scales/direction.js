// "direction": azimuth on a top view (circle around a head) + elevation on a side view.
//
// Angles follow scale.convention:
//   "ccw" (default, SOFA/AES69): 0° = front, +90° = left,  180° = back
//   "cw":                        0° = front, +90° = right, 180° = back
// Elevation: 0° = ear level, +90° = above, -90° = below.
//
// No angle is written on the screen unless the config asks for it (axis.ticks, scale.showValue):
// as on the continuous scale, numbers could bias the answer.
(function (RAT) {
  'use strict';
  var h = RAT.h;
  var s = RAT.s;

  var R = 95; // radius of the response circle / arc
  var DEG = Math.PI / 180;

  // ---------------------------------------------------------------- angle helpers

  function isFullCircle(axis) {
    return axis.range[1] - axis.range[0] >= 360 - 1e-9;
  }

  /** Bring an azimuth into the configured range (clamping to the nearest end if outside). */
  function normAz(a, axis) {
    var lo = axis.range[0];
    var hi = axis.range[1];
    var x = ((((a - lo) % 360) + 360) % 360) + lo;
    if (isFullCircle(axis)) {
      if (Math.abs(x - lo) < 1e-9 && lo < 0) x = hi; // prefer 180 over -180
      return x;
    }
    if (x <= hi + 1e-9) return x;
    return x - hi <= lo + 360 - x ? hi : lo;
  }

  function circDist(a, b) {
    var d = Math.abs((((a - b) % 360) + 360) % 360);
    return Math.min(d, 360 - d);
  }

  function snapAz(a, axis) {
    if (axis.positions) {
      return axis.positions.reduce(function (best, p) { return circDist(p, a) < circDist(best, a) ? p : best; });
    }
    return normAz(Math.round(normAz(a, axis) / axis.step) * axis.step, axis);
  }

  function clamp(x, lo, hi) {
    return Math.min(hi, Math.max(lo, x));
  }

  function snapEl(e, axis) {
    e = clamp(e, axis.range[0], axis.range[1]);
    if (axis.positions) {
      return axis.positions.reduce(function (best, p) { return Math.abs(p - e) < Math.abs(best - e) ? p : best; });
    }
    return clamp(Math.round(e / axis.step) * axis.step, axis.range[0], axis.range[1]);
  }

  function greatCircle(az1, el1, az2, el2) {
    function v(az, el) {
      return [Math.cos(el * DEG) * Math.cos(az * DEG), Math.cos(el * DEG) * Math.sin(az * DEG), Math.sin(el * DEG)];
    }
    var a = v(az1, el1);
    var b = v(az2, el2);
    return Math.acos(clamp(a[0] * b[0] + a[1] * b[1] + a[2] * b[2], -1, 1));
  }

  /** Allowed pair nearest to the touched direction; an angle not touched yet (null) does not count. */
  function nearestPair(pairs, az, el) {
    var best = null;
    var bestDist = Infinity;
    pairs.forEach(function (p) {
      var d = az === null ? Math.abs(p.elevation - el)
        : el === null ? circDist(p.azimuth, az)
        : greatCircle(p.azimuth, p.elevation, az, el);
      if (d < bestDist) {
        best = p;
        bestDist = d;
      }
    });
    return best;
  }

  function fmt(x) {
    return (Math.round(x * 10) / 10) + '°';
  }

  /** Client coordinates -> SVG user units. */
  function svgPoint(svg, x, y) {
    var pt = svg.createSVGPoint();
    pt.x = x;
    pt.y = y;
    return pt.matrixTransform(svg.getScreenCTM().inverse());
  }

  function bindPicking(svg, onPoint, isEnabled) {
    function handle(x, y) {
      onPoint(svgPoint(svg, x, y));
    }
    RAT.onDrag(svg, {
      start: function (x, y) {
        if (!isEnabled()) return false;
        handle(x, y);
        return true;
      },
      move: handle,
    });
  }

  function speakerIcon(x, y, rotation) {
    return s('g', { transform: 'translate(' + x + ',' + y + ') rotate(' + rotation + ')', class: 'dir-speaker' },
      s('rect', { x: -8, y: -6, width: 16, height: 9, rx: 1.5 }),
      s('path', { d: 'M-5,3 L5,3 L7,8 L-7,8 Z' }));
  }

  function polyline(points) {
    return 'M' + points.map(function (p) { return p[0].toFixed(2) + ',' + p[1].toFixed(2); }).join('L');
  }

  /** Marks and numbers at the angles in axis.ticks. `pt` takes the angle as the config writes it. */
  function drawTicks(svg, axis, pt) {
    axis.ticks.forEach(function (t) {
      var p1 = pt(t, R - 6);
      var p2 = pt(t, R);
      var pn = pt(t, R - 17);
      svg.appendChild(s('line', { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], class: 'dir-tick' }));
      svg.appendChild(s('text', { x: pn[0], y: pn[1] + 3, class: 'dir-num' }, String(Math.round(t * 10) / 10)));
    });
  }

  function answerMarker(svg) {
    var line = s('line', { x1: 0, y1: 0, x2: 0, y2: 0, class: 'dir-answer-line', visibility: 'hidden' });
    var dot = s('circle', { cx: 0, cy: 0, r: 9, class: 'dir-answer', visibility: 'hidden' });
    svg.appendChild(line);
    svg.appendChild(dot);
    return function (point) {
      var vis = point ? 'visible' : 'hidden';
      line.setAttribute('visibility', vis);
      dot.setAttribute('visibility', vis);
      if (!point) return;
      line.setAttribute('x2', point[0]);
      line.setAttribute('y2', point[1]);
      dot.setAttribute('cx', point[0]);
      dot.setAttribute('cy', point[1]);
    };
  }

  // ---------------------------------------------------------------- top view (azimuth)

  function azimuthView(scale, onPick, isEnabled) {
    var axis = scale.azimuth;
    var labels = scale.labels;
    var ccw = scale.convention !== 'cw';
    function toCcw(az) { return ccw ? az : -az; } // convention -> ccw angle
    function fromCcw(a) { return ccw ? a : -a; }
    function pt(azCcw, r) { return [-r * Math.sin(azCcw * DEG), -r * Math.cos(azCcw * DEG)]; }

    var svg = s('svg', { viewBox: '-150 -140 300 280', class: 'dir-svg dir-azimuth' });
    var full = isFullCircle(axis);

    svg.appendChild(s('circle', { cx: 0, cy: 0, r: R, class: full ? 'dir-track' : 'dir-track dir-track-off' }));
    if (!full) {
      var pts = [];
      for (var a = axis.range[0]; a <= axis.range[1] + 1e-9; a += 1) pts.push(pt(toCcw(a), R));
      svg.appendChild(s('path', { d: polyline(pts), class: 'dir-arc' }));
    }

    drawTicks(svg, axis, function (az, r) { return pt(toCcw(az), r); });

    (axis.positions || []).forEach(function (p) {
      var q = pt(toCcw(p), R);
      svg.appendChild(s('circle', { cx: q[0], cy: q[1], r: 4, class: 'dir-pos' }));
    });

    // the listener faces "up" in the drawing, so their left is always on the left
    svg.appendChild(s('text', { x: 0, y: -R - 14, class: 'dir-label' }, labels.front));
    svg.appendChild(s('text', { x: 0, y: R + 24, class: 'dir-label' }, labels.back));
    svg.appendChild(s('text', { x: -(R + 14), y: 4, class: 'dir-label dir-label-end' }, labels.left));
    svg.appendChild(s('text', { x: R + 14, y: 4, class: 'dir-label dir-label-start' }, labels.right));

    (scale.showLoudspeakers || []).forEach(function (spk) {
      var a = toCcw(spk.azimuth);
      var q = pt(a, R * 0.55);
      svg.appendChild(speakerIcon(q[0], q[1], -a));
    });

    svg.appendChild(s('g', { class: 'dir-head' },
      s('ellipse', { cx: -21, cy: 0, rx: 4, ry: 8 }),
      s('ellipse', { cx: 21, cy: 0, rx: 4, ry: 8 }),
      s('circle', { cx: 0, cy: 0, r: 20 }),
      s('path', { d: 'M-6,-18 L0,-28 L6,-18 Z' })));

    var show = answerMarker(svg);

    bindPicking(svg, function (p) {
      if (Math.sqrt(p.x * p.x + p.y * p.y) < 12) return; // too close to the centre
      onPick(fromCcw(Math.atan2(-p.x, -p.y) / DEG));
    }, isEnabled);

    return {
      svg: svg,
      show: function (az) { show(az === null ? null : pt(toCcw(az), R)); },
    };
  }

  // ---------------------------------------------------------------- side view (elevation)

  function elevationView(scale, onPick, isEnabled) {
    var axis = scale.elevation;
    var labels = scale.labels;
    function pt(el, r) { return [r * Math.cos(el * DEG), -r * Math.sin(el * DEG)]; }
    function arc(lo, hi) {
      var pts = [];
      for (var e = lo; e <= hi + 1e-9; e += 1) pts.push(pt(e, R));
      return polyline(pts);
    }
    var svg = s('svg', { viewBox: '-55 -140 220 280', class: 'dir-svg dir-elevation' });

    svg.appendChild(s('path', { d: arc(-90, 90), class: 'dir-arc-faint' }));
    svg.appendChild(s('path', { d: arc(axis.range[0], axis.range[1]), class: 'dir-arc' }));
    svg.appendChild(s('line', { x1: 0, y1: 0, x2: R, y2: 0, class: 'dir-horizon' }));

    drawTicks(svg, axis, pt);
    (axis.positions || []).forEach(function (p) {
      var q = pt(p, R);
      svg.appendChild(s('circle', { cx: q[0], cy: q[1], r: 4, class: 'dir-pos' }));
    });

    svg.appendChild(s('text', { x: 0, y: -R - 14, class: 'dir-label' }, labels.up));
    svg.appendChild(s('text', { x: 0, y: R + 24, class: 'dir-label' }, labels.down));
    svg.appendChild(s('text', { x: R + 14, y: 4, class: 'dir-label dir-label-start' }, labels.front));

    // loudspeakers (side view): one icon per distinct elevation
    var seen = {};
    (scale.showLoudspeakers || []).forEach(function (spk) {
      if (seen[spk.elevation]) return;
      seen[spk.elevation] = true;
      var q = pt(spk.elevation, R * 0.55);
      svg.appendChild(speakerIcon(q[0], q[1], 90 - spk.elevation));
    });

    svg.appendChild(s('g', { class: 'dir-head' },
      s('circle', { cx: 0, cy: 0, r: 20 }),
      s('path', { d: 'M18,-6 L28,0 L18,6 Z' }),
      s('ellipse', { cx: -3, cy: 0, rx: 4, ry: 7, class: 'dir-ear' })));

    var show = answerMarker(svg);

    bindPicking(svg, function (p) {
      if (Math.sqrt(p.x * p.x + p.y * p.y) < 12) return;
      onPick(Math.atan2(-p.y, Math.abs(p.x)) / DEG);
    }, isEnabled);

    return {
      svg: svg,
      show: function (el) { show(el === null ? null : pt(el, R)); },
    };
  }

  // ---------------------------------------------------------------- scale

  RAT.scales = RAT.scales || {};
  RAT.scales.direction = function (scale, opts) {
    var hasAzimuth = !!scale.azimuth;
    var hasElevation = !!scale.elevation;
    var enabled = true;
    // What the participant touched. With pairs the answer can differ from it: the touch is kept so
    // that passing over a pair (e.g. the top, whose azimuth is 0) does not change the other angle.
    var touchedAz = null;
    var touchedEl = null;
    var az = null; // answer
    var el = null;
    var readout = scale.showValue ? h('div', { class: 'dir-readout' }) : null;
    var azView = null;
    var elView = null;

    function updateReadout() {
      if (!readout) return;
      var parts = [];
      if (hasAzimuth) parts.push('Az ' + (az !== null ? fmt(az) : '—'));
      if (hasElevation) parts.push('El ' + (el !== null ? fmt(el) : '—'));
      readout.textContent = parts.join(' · ');
    }

    function apply() {
      az = touchedAz;
      el = touchedEl;
      if (scale.pairs) {
        var pair = nearestPair(scale.pairs, touchedAz, touchedEl);
        if (touchedAz !== null) az = pair.azimuth;
        if (touchedEl !== null) el = pair.elevation;
      }
      if (azView) azView.show(az);
      if (elView) elView.show(el);
      updateReadout();
      opts.onChange();
    }

    function isEnabled() { return enabled; }

    if (hasAzimuth) {
      azView = azimuthView(scale, function (a) {
        touchedAz = snapAz(a, scale.azimuth);
        apply();
      }, isEnabled);
    }

    if (hasElevation) {
      elView = elevationView(scale, function (e) {
        touchedEl = snapEl(e, scale.elevation);
        apply();
      }, isEnabled);
    }

    var root = h('div', { class: 'scale scale-direction' },
      h('div', { class: 'dir-views' },
        azView ? h('div', { class: 'dir-fig' }, h('div', { class: 'dir-caption' }, opts.text.azimuthTitle), azView.svg) : null,
        elView ? h('div', { class: 'dir-fig' }, h('div', { class: 'dir-caption' }, opts.text.elevationTitle), elView.svg) : null),
      readout);
    updateReadout();

    return {
      el: root,
      value: function () {
        if ((hasAzimuth && az === null) || (hasElevation && el === null)) return null;
        return { azimuth: az, elevation: el };
      },
      setEnabled: function (on) {
        enabled = on;
        RAT.toggleClass(root, 'disabled', !on);
      },
    };
  };
})(window.RAT = window.RAT || {});
