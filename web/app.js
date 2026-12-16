// Tablet UI: home -> one page per trial -> finish. Audio plays on the computer.
(function (RAT) {
  'use strict';
  var h = RAT.h;
  var clear = RAT.clear;
  var get = RAT.get;
  var post = RAT.post;

  var STORAGE_KEY = 'remote-audio-test-session';
  var root = document.getElementById('app');
  var banner = document.getElementById('banner');
  var toast = document.getElementById('toast');

  var config = null;
  var text = {};
  var session = null; // {sessionId, participantId, trials, answered: {index: true}}
  var page = null; // current trial page state
  var pollTimer = null;

  // ---------------------------------------------------------------- utils

  RAT.onConnectionChange(function (online) {
    banner.hidden = online;
  });

  var toastTimer = null;
  function showToast(message) {
    toast.textContent = message;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.hidden = true; }, 4000);
  }

  function reportError(err) {
    if (err && err.status === 0) return; // offline: the banner already says so
    showToast((err && err.message) || String(err));
  }

  function fill(template, values) {
    return template.replace(/\{(\w+)\}/g, function (m, k) { return k in values ? values[k] : m; });
  }

  function card() {
    return h('div', { class: 'ui-card' }, Array.prototype.slice.call(arguments));
  }

  function storageGet() {
    try { return localStorage.getItem(STORAGE_KEY); } catch (e) { return null; }
  }
  function storageSet(v) {
    try {
      if (v) localStorage.setItem(STORAGE_KEY, v);
      else localStorage.removeItem(STORAGE_KEY);
    } catch (e) { /* private mode */ }
  }

  function answeredCount() {
    return Object.keys(session.answered).length;
  }

  // ---------------------------------------------------------------- home

  function loadConfig() {
    return get('/api/config').catch(function () {
      return new Promise(function (resolve) { setTimeout(resolve, 2000); }).then(loadConfig);
    });
  }

  function init() {
    root.appendChild(card(h('p', null, 'Carregando...')));
    loadConfig().then(function (cfg) {
      config = cfg;
      text = cfg.uiText;
      banner.textContent = text.connectionLost;
      document.title = cfg.homeInfo.title || document.title;

      return loadSavedSession();
    }).then(function (saved) {
      if (saved) showResume(saved);
      else showHome();
    });
  }

  /** The session this browser was in, if it can be continued. */
  function loadSavedSession() {
    var saved = storageGet();
    if (!saved) return null;
    return get('/api/session?id=' + encodeURIComponent(saved)).then(function (s) {
      if (!s.finished && s.answered.length < s.total) return s;
      storageSet(null);
      return null;
    }, function (err) {
      if (err.status === 404) { // the server doesn't know it: nothing to continue
        storageSet(null);
        return null;
      }
      // connection failure: keep the session and try again
      return new Promise(function (resolve) { setTimeout(resolve, 2000); }).then(loadSavedSession);
    });
  }

  /** Asks whether to continue an interrupted session. */
  function showResume(s) {
    stopPolling();
    page = null;
    var overBtn = h('button', { class: 'btn', type: 'button' }, text.startOver);
    overBtn.addEventListener('click', function () {
      overBtn.disabled = true;
      createSession(s.participantId, true).catch(function (err) {
        reportError(err);
        overBtn.disabled = false;
      });
    });
    var resumeBtn = h('button', { class: 'btn btn-primary resume-btn', type: 'button' }, text.resume);
    resumeBtn.addEventListener('click', function () {
      resumeBtn.disabled = true;
      post('/api/resume', { sessionId: s.sessionId }).then(beginSession).catch(function (err) {
        reportError(err);
        resumeBtn.disabled = false;
      });
    });
    clear(root);
    root.appendChild(card(
      h('div', { class: 'ui-title' }, text.resumeTitle),
      h('div', { class: 'ui-body resume-info' }, fill(text.resumeInfo, {
        participant: s.participantId, answered: s.answered.length, total: s.total,
      })),
      resumeBtn,
      overBtn,
      h('button', { class: 'btn btn-link', type: 'button', onclick: showHome }, text.back)));
  }

  function createSession(participantId, startOver) {
    return post('/api/session', {
      participantId: participantId, startOver: !!startOver,
    }).then(function (res) {
      if (res.interrupted) showResume(res.interrupted);
      else beginSession(res);
    });
  }

  function showHome() {
    stopPolling();
    page = null;
    var home = config.homeInfo;
    var idLabel = home.participantIdLabel || text.participantIdLabel;
    var idInput = h('input', {
      class: 'text-input', type: 'text', autocomplete: 'off', autocapitalize: 'off',
      autocorrect: 'off', spellcheck: 'false', placeholder: idLabel,
    });
    var startBtn = h('button', { class: 'btn btn-primary', type: 'button' }, home.buttonText || text.start);

    function start() {
      var pid = idInput.value.trim();
      if (home.askParticipantId && !pid) {
        showToast(text.participantIdRequired);
        idInput.focus();
        return;
      }
      startBtn.disabled = true;
      createSession(pid, false).catch(function (err) {
        reportError(err);
        startBtn.disabled = false;
      });
    }
    startBtn.addEventListener('click', start);
    idInput.addEventListener('keydown', function (e) { if (e.keyCode === 13) start(); });

    clear(root);
    root.appendChild(card(
      h('div', { class: 'ui-title' }, home.title),
      h('div', { class: 'ui-body pre-line' }, home.message),
      home.askParticipantId ? h('label', { class: 'field' }, h('span', { class: 'ui-label' }, idLabel), idInput) : null,
      startBtn));
  }

  function beginSession(s) {
    var answered = {};
    (s.answered || []).forEach(function (i) { answered[i] = true; });
    session = { sessionId: s.sessionId, participantId: s.participantId, trials: s.trials, answered: answered };
    storageSet(session.sessionId);
    nextTrial();
  }

  function nextTrial() {
    var next = null;
    for (var i = 0; i < session.trials.length; i++) {
      if (!session.answered[session.trials[i].trialIndex]) {
        next = session.trials[i];
        break;
      }
    }
    if (next) showTrial(next);
    else finish();
  }

  // ---------------------------------------------------------------- trial page

  function createScale(scale, onChange) {
    var factory = RAT.scales[scale.type];
    if (!factory) {
      return {
        el: h('div', { class: 'error' }, 'Escala não suportada: ' + scale.type),
        value: function () { return null; },
        setEnabled: function () {},
      };
    }
    return factory(scale, { onChange: onChange, text: text });
  }

  function showTrial(trial) {
    stopPolling();
    var q = config.questions[trial.questionIndex];
    var blocks = [];
    var submitBtn = h('button', { class: 'btn btn-primary', type: 'button', disabled: true }, q.submitButtonText);

    var commands = {
      text: text,
      maxPlays: q.maxPlays,
      onPlay: function (stim, position) {
        command('/api/play', { role: stim.role, index: stim.index, position: position });
      },
      onPause: function () { command('/api/pause'); },
      onSeek: function (position) { command('/api/seek', { position: position }); },
    };

    function updateSubmit() {
      submitBtn.disabled = !blocks.every(function (b) { return !b.scale || b.scale.value() !== null; });
    }

    function addBlock(stim, rated) {
      var block = { stim: stim, scale: null, player: null, hint: null, unlocked: !q.mustPlayBeforeAnswer || stim.kind !== 'audio' };
      var parts = [];
      if (stim.prompt) parts.push(h('h2', { class: 'ui-prompt' }, stim.prompt));
      if (stim.kind === 'audio') {
        block.player = RAT.createPlayer(stim, commands);
        parts.push(block.player.el);
      } else {
        parts.push(h('div', { class: 'text-signal' }, stim.text));
      }
      if (rated) {
        block.scale = createScale(q.scale, updateSubmit);
        block.hint = h('div', { class: 'hint' }, text.mustPlayFirst);
        block.hint.hidden = block.unlocked;
        block.scale.setEnabled(block.unlocked);
        parts.push(block.hint, block.scale.el);
      }
      blocks.push(block);
      return h('section', { class: 'audio-block role-' + stim.role }, parts);
    }

    var st = q.stimuli;
    var sections = []
      .concat(st.references.map(function (s) { return addBlock(s, q.referenceEvaluated); }))
      .concat(trial.testSignalOrder.map(function (i) { return addBlock(st.testSignals[i], true); }))
      .concat(st.anchors.map(function (s) { return addBlock(s, q.anchorEvaluated); }));

    var total = session.trials.length;
    var current = answeredCount() + 1;

    clear(root);
    root.appendChild(card(
      !config.showProgress ? null : h('div', { class: 'progress' },
        h('span', null, fill(text.progress, { current: current, total: total })),
        h('div', { class: 'progress-bar' }, h('i', { style: 'width:' + ((current - 1) / total) * 100 + '%' }))),
      q.name ? h('div', { class: 'ui-title' }, q.name) : null,
      q.description ? h('div', { class: 'ui-body pre-line' }, q.description) : null,
      sections,
      submitBtn));
    window.scrollTo(0, 0);

    page = {
      trial: trial,
      started: Date.now(),
      applyStatus: function (status) {
        blocks.forEach(function (b) {
          if (b.player) b.player.update(status);
          if (!b.unlocked && status.plays && status.plays[b.stim.key] > 0) {
            b.unlocked = true;
            if (b.scale) b.scale.setEnabled(true);
            if (b.hint) b.hint.hidden = true;
          }
        });
      },
    };
    var thisPage = page;

    submitBtn.addEventListener('click', function () {
      submitBtn.disabled = true;
      var responses = blocks.filter(function (b) { return b.scale; }).map(function (b) {
        return Object.assign({ role: b.stim.role, index: b.stim.index }, b.scale.value());
      });
      post('/api/answer', {
        sessionId: session.sessionId,
        trialIndex: trial.trialIndex,
        responses: responses,
        elapsedMs: Date.now() - thisPage.started,
      }).then(function () {
        session.answered[trial.trialIndex] = true;
        nextTrial();
      }, function (err) {
        reportError(err);
        submitBtn.disabled = false;
      });
    });

    // fresh page: stop whatever was playing and forget old positions
    post('/api/stop', { reset: true, sessionId: session.sessionId, trialIndex: trial.trialIndex })
      .then(function (status) { if (page === thisPage) page.applyStatus(status); }, reportError)
      .then(startPolling);
  }

  function command(path, body) {
    if (!page) return;
    var thisPage = page;
    post(path, Object.assign({ sessionId: session.sessionId, trialIndex: page.trial.trialIndex }, body || {}))
      .then(function (status) {
        if (page !== thisPage) return;
        page.applyStatus(status);
        schedulePoll(status);
      }, reportError);
  }

  // ---------------------------------------------------------------- polling

  function stopPolling() {
    clearTimeout(pollTimer);
    pollTimer = null;
  }

  function schedulePoll(status) {
    clearTimeout(pollTimer);
    var playing = status && status.state === 'playing';
    pollTimer = setTimeout(poll, playing ? 250 : 1000);
  }

  function poll() {
    if (!page) return;
    var thisPage = page;
    get('/api/status?session=' + encodeURIComponent(session.sessionId) + '&trial=' + page.trial.trialIndex)
      .then(function (status) {
        if (page !== thisPage) return;
        page.applyStatus(status);
        schedulePoll(status);
      }, function () {
        if (page === thisPage) schedulePoll(null); // offline: banner shown, keep trying
      });
  }

  function startPolling() {
    stopPolling();
    poll();
  }

  // ---------------------------------------------------------------- finish

  function finish() {
    stopPolling();
    page = null;
    post('/api/finish', { sessionId: session.sessionId }).catch(reportError);
    storageSet(null);
    var fin = config.finishInfo;
    clear(root);
    root.appendChild(card(
      h('div', { class: 'ui-title' }, fin.title || text.finishTitle),
      h('div', { class: 'ui-body pre-line' }, fin.message || text.finishMessage),
      h('button', { class: 'btn', type: 'button', onclick: showHome }, 'Nova sessão')));
  }

  RAT.started = true;
  init();
})(window.RAT = window.RAT || {});
