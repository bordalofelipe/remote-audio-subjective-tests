// Talks to the server's JSON API, shows the "connection lost" banner and reports
// JavaScript errors to the server console (tablets have no developer tools).
(function (RAT) {
  'use strict';

  var listeners = [];
  var online = true;

  function setOnline(value) {
    if (value === online) return;
    online = value;
    listeners.forEach(function (fn) { fn(online); });
  }

  RAT.onConnectionChange = function (fn) {
    listeners.push(fn);
  };

  function ApiError(message, status) {
    this.message = message;
    this.status = status;
  }
  RAT.ApiError = ApiError;

  RAT.api = function (method, path, body) {
    var opts = { method: method, cache: 'no-store' };
    if (body) {
      opts.headers = { 'Content-Type': 'application/json' };
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (res) {
      setOnline(true);
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) throw new ApiError(data.error || ('HTTP ' + res.status), res.status);
        return data;
      });
    }, function () {
      setOnline(false);
      throw new ApiError('offline', 0);
    });
  };

  RAT.get = function (path) { return RAT.api('GET', path); };
  RAT.post = function (path, body) { return RAT.api('POST', path, body || {}); };

  // JavaScript errors are reported by the inline script in index.html; here only the
  // promise rejections that are not API errors handled by the UI.
  window.addEventListener('unhandledrejection', function (e) {
    var r = e.reason;
    if (r instanceof ApiError) return;
    if (RAT.reportError) RAT.reportError(r && r.message ? r.message : String(r), 'promise');
  });
})(window.RAT = window.RAT || {});
