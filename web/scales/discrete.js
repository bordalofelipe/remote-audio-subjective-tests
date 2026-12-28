// "discrete": one button per label (radio group), like the original RadioGroup.
(function (RAT) {
  'use strict';
  var h = RAT.h;
  var groupCounter = 0;

  RAT.scales = RAT.scales || {};
  RAT.scales.discrete = function (scale, opts) {
    var name = 'discrete-' + (++groupCounter);
    var selected = null;
    // \n in a label breaks the line; every button then gets the height of the tallest one.
    var lines = Math.max.apply(null, scale.labels.map(function (label) {
      return String(label).split('\n').length;
    }));
    var height = lines > 1
      ? 'min-height:calc(1.6rem + 2px + ' + lines * 1.2 + ' * var(--font-size-label))' : null;
    var options = scale.labels.map(function (label, i) {
      var input = h('input', { type: 'radio', name: name, value: String(i) });
      input.addEventListener('change', function () {
        selected = i;
        opts.onChange();
      });
      return h('label', { class: 'option' }, input, h('span', { style: height }, label));
    });
    var el = h('div', { class: 'scale scale-discrete' + (lines > 1 ? ' multiline' : ''), role: 'radiogroup' }, options);

    return {
      el: el,
      value: function () {
        if (selected === null) return null;
        var values = scale.values || [];
        return { label: scale.labels[selected], value: values[selected] !== undefined ? values[selected] : selected };
      },
      setEnabled: function (on) {
        RAT.toggleClass(el, 'disabled', !on);
        Array.prototype.forEach.call(el.querySelectorAll('input'), function (i) { i.disabled = !on; });
      },
    };
  };
})(window.RAT = window.RAT || {});
