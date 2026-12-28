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

    // Only what is in `labels` is shown: numbers the config didn't ask for would bias the answer.
    // One label per value sits on that value. Otherwise the values are the edges of bands and
    // labels[i] is centred between values[i] and values[i + 1], as in the original project
    // (5 quality labels with values 0, 20 ... 100: "Bad" at 10, "Excellent" at 90).
    var labels = scale.labels || [];
    var edges = scale.values || [];
    if (edges.length < labels.length) { // not enough values: equal bands over the whole range
      edges = labels.concat('').map(function (_, i) { return min + ((max - min) * i) / labels.length; });
    }
    function at(v) { return 'left:' + ((v - min) / (max - min)) * 100 + '%'; }
    var marks = labels.join('') === '' ? null : h('div', { class: 'marks' },
      edges.map(function (v) { return h('i', { class: 'mark-tick', style: at(v) }); }),
      labels.map(function (label, i) {
        var v = edges.length === labels.length ? edges[i] : (edges[i] + edges[i + 1]) / 2;
        return h('span', { class: 'mark-label', style: at(v) }, label);
      }));

    // Labels break only where the config has \n; the extra lines need room below the track.
    var extraLines = Math.max.apply(null, [1].concat(labels.map(function (label) {
      return String(label).split('\n').length;
    }))) - 1;
    var room = marks && extraLines
      ? 'padding-bottom:calc(2rem + ' + extraLines * 1.2 + ' * var(--font-size-label))' : null;

    var border = scale.borderLabels || [];
    var el = h('div', { class: 'scale scale-continuous' },
      h('div', { class: marks ? 'slider-row' : 'slider-row no-marks' },
        border[0] ? h('span', { class: 'border-label' }, border[0]) : null,
        h('div', { class: marks ? 'slider-wrap has-marks' : 'slider-wrap', style: room }, input, marks),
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
