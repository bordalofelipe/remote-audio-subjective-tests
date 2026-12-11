// "dropdown": a <select>, like the original MUI Select.
(function (RAT) {
  'use strict';
  var h = RAT.h;

  RAT.scales = RAT.scales || {};
  RAT.scales.dropdown = function (scale, opts) {
    var select = h('select', { class: 'dropdown' },
      h('option', { value: '', disabled: true, selected: true }, opts.text.select),
      scale.labels.map(function (label, i) { return h('option', { value: String(i) }, label); }));
    select.addEventListener('change', opts.onChange);
    var el = h('div', { class: 'scale scale-dropdown' }, select);

    return {
      el: el,
      value: function () {
        if (select.value === '') return null;
        var i = Number(select.value);
        var values = scale.values || [];
        return { label: scale.labels[i], value: values[i] !== undefined ? values[i] : i };
      },
      setEnabled: function (on) {
        select.disabled = !on;
        RAT.toggleClass(el, 'disabled', !on);
      },
    };
  };
})(window.RAT = window.RAT || {});
