// Tiny DOM helpers.
// All web/ scripts are plain ES2015 (no modules, no async/await, no ??/?., no CSS gap/min()),
// so the page runs on old Android WebViews (e.g. Nexus 7 with LineageOS 14.1 / Android 7.1).
(function (RAT) {
  'use strict';

  function appendChildren(el, children) {
    children.forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      if (Array.isArray(c)) {
        appendChildren(el, c);
        return;
      }
      el.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
    });
  }

  function setAttrs(el, attrs, isSvg) {
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class' && !isSvg) el.className = v;
      else if (k.slice(0, 2) === 'on' && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : v);
    });
  }

  RAT.h = function (tag, attrs) {
    var el = document.createElement(tag);
    setAttrs(el, attrs, false);
    appendChildren(el, Array.prototype.slice.call(arguments, 2));
    return el;
  };

  RAT.s = function (tag, attrs) {
    var el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    setAttrs(el, attrs, true);
    appendChildren(el, Array.prototype.slice.call(arguments, 2));
    return el;
  };

  RAT.clear = function (el) {
    while (el.firstChild) el.removeChild(el.firstChild);
  };

  RAT.toggleClass = function (el, name, on) {
    if (on) el.classList.add(name);
    else el.classList.remove(name);
  };

  RAT.pad2 = function (n) {
    return n < 10 ? '0' + n : String(n);
  };

  /** Pointer press / drag / release, with touch + mouse fallback for browsers without Pointer Events. */
  RAT.onDrag = function (el, handlers) {
    var active = false;
    function start(e, x, y) {
      if (handlers.start && handlers.start(x, y) === false) return;
      active = true;
      if (e.cancelable) e.preventDefault();
    }
    function move(e, x, y) {
      if (!active) return;
      if (handlers.move) handlers.move(x, y);
      if (e.cancelable) e.preventDefault();
    }
    function end() {
      if (!active) return;
      active = false;
      if (handlers.end) handlers.end();
    }
    if (window.PointerEvent) {
      el.addEventListener('pointerdown', function (e) {
        start(e, e.clientX, e.clientY);
        if (active && el.setPointerCapture) {
          try { el.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        }
      });
      el.addEventListener('pointermove', function (e) { move(e, e.clientX, e.clientY); });
      el.addEventListener('pointerup', end);
      el.addEventListener('pointercancel', end);
    } else {
      el.addEventListener('touchstart', function (e) {
        var t = e.changedTouches[0];
        start(e, t.clientX, t.clientY);
      });
      el.addEventListener('touchmove', function (e) {
        var t = e.changedTouches[0];
        move(e, t.clientX, t.clientY);
      });
      el.addEventListener('touchend', end);
      el.addEventListener('touchcancel', end);
      el.addEventListener('mousedown', function (e) {
        start(e, e.clientX, e.clientY);
        if (!active) return;
        var mm = function (ev) { move(ev, ev.clientX, ev.clientY); };
        var mu = function () {
          document.removeEventListener('mousemove', mm);
          document.removeEventListener('mouseup', mu);
          end();
        };
        document.addEventListener('mousemove', mm);
        document.addEventListener('mouseup', mu);
      });
    }
  };

  /** Fires after a tap/click on an element ends (pointerup, touchend or mouseup). */
  RAT.onRelease = function (el, fn) {
    if (window.PointerEvent) el.addEventListener('pointerup', fn);
    else {
      el.addEventListener('touchend', fn);
      el.addEventListener('mouseup', fn);
    }
  };
})(window.RAT = window.RAT || {});
