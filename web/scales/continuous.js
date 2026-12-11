// "continuous": slider with marks and border labels, like the original MUI Slider.
// Stays "untouched" (no thumb, no value) until the first interaction.
(function (RAT) {
  'use strict';
  var h = RAT.h;

  RAT.scales = RAT.scales || {};
  RAT.scales.continuous = function (scale, opts) {
    var range = scale.range || [0, 100];
    var min = range[0];
    var max = range[1];
    var touched = false;

    var input = h('input', {
      type: 'range', min: min, max: max, step: scale.step || 1, value: (min + max) / 2, class: 'slider untouched',
    });
    function touch() {
      if (input.disabled) return;
      if (!touched) {
        touched = true;
        input.classList.remove('untouched');
      }
      opts.onChange();
    }
    input.addEventListener('input', touch);
    input.addEventListener('change', touch);
    // tapping exactly on the initial value fires no input event: count the tap itself
    RAT.onRelease(input, touch);

    // marks: values[i] positioned on the track, labelled with labels[i] (or the value)
    var values = scale.values || [];
    var labels = scale.labels || [];
    var marks = h('div', { class: 'marks' }, values.map(function (v, i) {
      var pct = ((v - min) / (max - min)) * 100;
      var text = labels.length === values.length ? labels[i] : (labels.length > 1 ? '' : String(v));
      return h('span', { class: 'mark', style: 'left:' + pct + '%' }, h('i'), h('em', null, text));
    }));
    // labels without values (e.g. 5 quality labels): spread them evenly
    var spread = labels.length > 1 && labels.length !== values.length
      ? h('div', { class: 'spread-labels' }, labels.map(function (l) { return h('span', null, l); }))
      : null;

    var border = scale.borderLabels || [];
    var el = h('div', { class: 'scale scale-continuous' },
      h('div', { class: 'slider-row' },
        border[0] ? h('span', { class: 'border-label' }, border[0]) : null,
        h('div', { class: 'slider-wrap' }, input, marks, spread),
        border[1] ? h('span', { class: 'border-label' }, border[1]) : null));

    return {
      el: el,
      value: function () {
        return touched ? { value: Number(input.value) } : null;
      },
      setEnabled: function (on) {
        input.disabled = !on;
        RAT.toggleClass(el, 'disabled', !on);
      },
    };
  };
})(window.RAT = window.RAT || {});
