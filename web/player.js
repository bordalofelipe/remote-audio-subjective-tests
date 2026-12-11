// Remote player: looks like an audio player, but only sends commands to the computer.
(function (RAT) {
  'use strict';
  var h = RAT.h;

  RAT.formatTime = function (seconds) {
    var s = Math.max(0, Math.floor(seconds || 0));
    return Math.floor(s / 60) + ':' + RAT.pad2(s % 60);
  };

  /**
   * @param stim  stimulus from the config ({key, duration, ...})
   * @param ctx   {text, maxPlays, onPlay(stim, position|null), onPause(), onSeek(position)}
   */
  RAT.createPlayer = function (stim, ctx) {
    var duration = stim.duration || 0;
    var dragging = false;
    var pending = null; // position chosen on the slider while this stimulus is not active
    var active = false;
    var playing = false;
    var blocked = false;

    var button = h('button', { class: 'play-btn', type: 'button', 'aria-label': ctx.text.play });
    var slider = h('input', {
      class: 'seek', type: 'range', min: 0, max: duration, step: 0.01, value: 0, 'aria-label': 'Posição',
    });
    var time = h('span', { class: 'time' }, '0:00 / ' + RAT.formatTime(duration));
    var plays = h('span', { class: 'plays' });
    var el = h('div', { class: 'player' }, button, h('div', { class: 'seek-wrap' }, slider), time, plays);

    function showPosition(pos) {
      if (!dragging) slider.value = pos;
      time.textContent = RAT.formatTime(pos) + ' / ' + RAT.formatTime(duration);
    }

    var drawn = null;
    function setButton() {
      button.disabled = blocked && !playing;
      if (drawn === playing) return; // redraw only on change: replacing nodes mid-tap swallows the tap
      drawn = playing;
      RAT.toggleClass(button, 'is-playing', playing);
      button.innerHTML = playing
        ? '<svg viewBox="0 0 24 24" width="26" height="26"><rect x="6" y="5" width="4" height="14" fill="#fff"/><rect x="14" y="5" width="4" height="14" fill="#fff"/></svg>'
        : '<svg viewBox="0 0 24 24" width="26" height="26"><path d="M8 5v14l11-7z" fill="#fff"/></svg>';
      button.setAttribute('aria-label', playing ? ctx.text.pause : ctx.text.play);
    }

    button.addEventListener('click', function () {
      if (playing) ctx.onPause();
      else {
        var pos = pending;
        pending = null;
        ctx.onPlay(stim, pos);
      }
    });

    slider.addEventListener('touchstart', function () { dragging = true; });
    slider.addEventListener('mousedown', function () { dragging = true; });
    slider.addEventListener('input', function () {
      dragging = true;
      time.textContent = RAT.formatTime(slider.value) + ' / ' + RAT.formatTime(duration);
    });
    slider.addEventListener('change', function () {
      dragging = false;
      var pos = parseFloat(slider.value);
      if (active) ctx.onSeek(pos);
      else {
        pending = pos;
        showPosition(pos);
      }
    });
    RAT.onRelease(slider, function () {
      // 'change' may not fire if the thumb didn't move
      setTimeout(function () { dragging = false; }, 0);
    });

    setButton();

    return {
      el: el,
      /** status: server status for the current page */
      update: function (status) {
        var key = stim.key;
        var positions = status.positions || {};
        var playsMap = status.plays || {};
        active = status.stimulus === key;
        playing = active && status.state === 'playing';
        RAT.toggleClass(el, 'active', active && status.state !== 'stopped');
        var pos;
        if (active) pos = status.position;
        else if (pending !== null) pos = pending;
        else pos = positions[key] || 0;
        showPosition(pos);

        var count = playsMap[key] || 0;
        var midway = positions[key] > 0.05 || (active && status.state === 'paused');
        blocked = ctx.maxPlays !== null && ctx.maxPlays !== undefined &&
          count >= ctx.maxPlays && !midway && pending === null;
        if (ctx.maxPlays !== null && ctx.maxPlays !== undefined) plays.textContent = count + '/' + ctx.maxPlays;
        setButton();
      },
    };
  };
})(window.RAT = window.RAT || {});
