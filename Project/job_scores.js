// Builds the dashboard's job rows, with the match score and its breakdown.
//
// dashboard.html calls CareerPilotScores.renderRow() for every job that
// /latest_jobs returns. Job titles and descriptions come from other companies'
// job boards and the scores from a language model, so everything is set as
// text and links are only kept when they are http or https.
(function (root) {
  // The same weights as Project/resume_scoring.py.
  var PARTS = [
    { key: 'skills', label: 'Skills', weight: 50 },
    { key: 'experience', label: 'Experience', weight: 35 },
    { key: 'education', label: 'Education', weight: 15 },
  ];
  var SHORT_DESCRIPTION = 110;

  function asScore(value) {
    var number = Number(value);
    if (value === null || value === undefined || value === '' || !isFinite(number)) return null;
    return Math.max(0, Math.min(100, Math.round(number)));
  }

  function overallScore(job) {
    return asScore(job.resumeScore !== undefined ? job.resumeScore : job.score);
  }

  function scoreClass(score) {
    if (score === null) return 'score-none';
    if (score >= 90) return 'score-high';
    if (score >= 70) return 'score-medium';
    return 'score-low';
  }

  function breakdown(job) {
    var parts = job.scoreBreakdown;
    if (!parts || typeof parts !== 'object') return [];
    var rows = [];
    PARTS.forEach(function (part) {
      var score = asScore(parts[part.key]);
      if (score !== null) rows.push({ key: part.key, label: part.label, weight: part.weight, score: score });
    });
    return rows;
  }

  function skillList(value) {
    if (!Array.isArray(value)) return [];
    return value.filter(function (item) {
      return typeof item === 'string' && item.trim();
    }).slice(0, 6);
  }

  function safeLink(url) {
    return typeof url === 'string' && /^https?:\/\//i.test(url) ? url : '';
  }

  function truncate(text, maxLength) {
    if (!text) return '';
    if (text.length <= maxLength) return text;
    return text.slice(0, maxLength).replace(/\s+\S*$/, '') + '...';
  }

  function byScore(a, b) {
    var left = overallScore(a);
    var right = overallScore(b);
    return (right === null ? -1 : right) - (left === null ? -1 : left);
  }

  function el(doc, tag, className, text) {
    var node = doc.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function cell(doc, text) {
    return el(doc, 'td', '', text);
  }

  function scoreCell(doc, job) {
    var score = overallScore(job);
    var td = el(doc, 'td', 'score ' + scoreClass(score));
    td.appendChild(el(doc, 'div', 'score-total', score === null ? 'Not scored' : score + '%'));

    var parts = breakdown(job);
    if (parts.length) {
      var list = el(doc, 'ul', 'score-parts');
      parts.forEach(function (part) {
        var item = el(doc, 'li', 'score-part');
        item.setAttribute('title', part.label + ' counts for ' + part.weight + '% of the score');
        item.appendChild(el(doc, 'span', 'score-part-label', part.label));
        var bar = el(doc, 'span', 'score-bar');
        var fill = el(doc, 'span', 'score-bar-fill ' + scoreClass(part.score));
        fill.setAttribute('style', 'width:' + part.score + '%');
        bar.appendChild(fill);
        item.appendChild(bar);
        item.appendChild(el(doc, 'span', 'score-part-value', String(part.score)));
        list.appendChild(item);
      });
      td.appendChild(list);
    }

    var matched = skillList(job.matchedSkills);
    var missing = skillList(job.missingSkills);
    if (matched.length) td.appendChild(el(doc, 'div', 'skills skills-matched', 'Has ' + matched.join(', ')));
    if (missing.length) td.appendChild(el(doc, 'div', 'skills skills-missing', 'Missing ' + missing.join(', ')));
    if (typeof job.scoreSummary === 'string' && job.scoreSummary.trim()) {
      td.appendChild(el(doc, 'div', 'score-summary', job.scoreSummary.trim()));
    }
    return td;
  }

  function descriptionCell(doc, description) {
    var td = el(doc, 'td');
    td.appendChild(el(doc, 'span', 'desc-short', truncate(description, SHORT_DESCRIPTION)));
    var full = el(doc, 'span', 'desc-full', description);
    full.setAttribute('style', 'display:none;');
    td.appendChild(full);
    if (description.length > SHORT_DESCRIPTION) {
      var toggle = el(doc, 'button', 'toggle-desc', '⋮ Show more');
      toggle.setAttribute('type', 'button');
      td.appendChild(toggle);
    }
    return td;
  }

  function actionsCell(doc, job, title, description) {
    var td = el(doc, 'td');
    td.setAttribute('style', 'min-width:200px;');
    var actions = el(doc, 'div', 'action-btns');
    var link = safeLink(job.companyUrl || job.url);
    if (link) {
      var apply = el(doc, 'a', 'apply-btn', 'Apply');
      apply.setAttribute('href', link);
      apply.setAttribute('target', '_blank');
      apply.setAttribute('rel', 'noopener noreferrer');
      actions.appendChild(apply);
    }
    var train = el(doc, 'button', 'apply-btn train-btn', 'Train');
    train.setAttribute('type', 'button');
    train.setAttribute('data-description', encodeURIComponent(description));
    train.setAttribute('data-title', encodeURIComponent(title));
    actions.appendChild(train);
    td.appendChild(actions);
    return td;
  }

  function renderRow(job, options) {
    var doc = (options && options.document) || root.document;
    var title = String(job.jobTitle || job.job_title || 'Job Title');
    var description = String(job.jobDescription || job.job_description || 'Job description not available');
    var row = el(doc, 'tr');
    row.appendChild(cell(doc, ''));
    row.childNodes[0].appendChild(el(doc, 'strong', '', title));
    row.appendChild(cell(doc, String(job.companyName || job.company_name || 'Company')));
    row.appendChild(cell(doc, String(job.location || job.job_location || 'Location')));
    row.appendChild(scoreCell(doc, job));
    row.appendChild(descriptionCell(doc, description));
    row.appendChild(actionsCell(doc, job, title, description));
    return row;
  }

  var api = {
    PARTS: PARTS,
    overallScore: overallScore,
    scoreClass: scoreClass,
    breakdown: breakdown,
    safeLink: safeLink,
    truncate: truncate,
    byScore: byScore,
    renderRow: renderRow,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.CareerPilotScores = api;
})(typeof window !== 'undefined' ? window : null);
