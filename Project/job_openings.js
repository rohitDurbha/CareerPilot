// Shows real openings from the public job boards on the search page.
//
// index.html calls CareerPilotOpenings.load() when the search form is sent.
// It asks the backend's /job_boards route for jobs that match the role and
// location, and lists them with a link to each posting. The job text comes
// from other companies' boards, so it is only ever set as text, never as HTML.
(function (root) {
  var MAX_SHOWN = 10;

  function openingsPath(keyword, location, limit) {
    var params = [
      'keyword=' + encodeURIComponent((keyword || '').trim()),
      'location=' + encodeURIComponent((location || '').trim()),
      'limit=' + (limit || MAX_SHOWN),
    ];
    return '/job_boards?' + params.join('&');
  }

  function postedLabel(iso, now) {
    var time = Date.parse(iso || '');
    if (isNaN(time)) return '';
    var days = Math.floor(((now || Date.now()) - time) / 86400000);
    if (days <= 0) return 'Posted today';
    if (days === 1) return 'Posted yesterday';
    if (days < 60) return 'Posted ' + days + ' days ago';
    return 'Posted ' + new Date(time).toISOString().slice(0, 10);
  }

  function safeLink(url) {
    return /^https:\/\//i.test(url || '') ? url : '';
  }

  function element(doc, tag, className, text) {
    var node = doc.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function summary(data, keyword, location) {
    var where = !location ? '' : /^remote$/i.test(location.trim()) ? ' that are remote' : ' in ' + location;
    var what = keyword ? keyword + ' openings' : 'openings';
    if (!data.count) return 'No live ' + what + where + ' on the job boards we search right now.';
    var shown = data.count < data.total ? data.count + ' of ' + data.total : String(data.count);
    return shown + ' live ' + what + where + ' from public company job boards.';
  }

  function render(container, data, options) {
    options = options || {};
    var doc = options.document || root.document;
    while (container.firstChild) container.removeChild(container.firstChild);
    container.appendChild(
      element(doc, 'p', 'openings-summary', summary(data, options.keyword, options.location))
    );
    var list = element(doc, 'ul', 'openings-list');
    (data.jobs || []).slice(0, MAX_SHOWN).forEach(function (job) {
      var item = element(doc, 'li', 'opening');
      var href = safeLink(job.companyUrl);
      var title = element(doc, href ? 'a' : 'span', 'opening-title', job.jobTitle || 'Untitled role');
      if (href) {
        title.setAttribute('href', href);
        title.setAttribute('target', '_blank');
        title.setAttribute('rel', 'noopener noreferrer');
      }
      item.appendChild(title);
      var details = [job.companyName, job.location, postedLabel(job.publishedAt, options.now)];
      item.appendChild(
        element(doc, 'span', 'opening-meta', details.filter(Boolean).join(' · '))
      );
      list.appendChild(item);
    });
    container.appendChild(list);
    return list.childNodes.length;
  }

  function showMessage(container, text, doc) {
    while (container.firstChild) container.removeChild(container.firstChild);
    container.appendChild(element(doc || root.document, 'p', 'openings-summary', text));
  }

  function load(container, keyword, location, fetchImpl) {
    var api = root.CareerPilot.api(openingsPath(keyword, location));
    showMessage(container, 'Looking for live openings…');
    return (fetchImpl || root.fetch)(api)
      .then(function (response) {
        if (!response.ok) throw new Error('status ' + response.status);
        return response.json();
      })
      .then(function (data) {
        return render(container, data, { keyword: keyword, location: location });
      })
      .catch(function () {
        showMessage(container, 'Live openings are not available here right now.');
        return 0;
      });
  }

  var api = {
    openingsPath: openingsPath,
    postedLabel: postedLabel,
    safeLink: safeLink,
    summary: summary,
    render: render,
    load: load,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.CareerPilotOpenings = api;
})(typeof window !== 'undefined' ? window : null);
