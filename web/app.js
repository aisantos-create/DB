const $ = (id) => document.getElementById(id);
const state = { dataset: null, source: null, busy: false, result: null, filter: 'all', objectUrl: null, modelRefresh: null, job: null };
const categories = [
  { key: 'good', label: 'Good technique', symbol: '✓', description: 'The movement pattern in your good-technique examples.' },
  { key: 'rotation', label: 'Limited rotation', symbol: '↻', description: 'Examples labeled with limited rotation through the stroke.' },
  { key: 'arm', label: 'Bending top arm', symbol: '⌁', description: 'Examples labeled with bending of the top arm.' },
];
const defaultLimits = [
  'This is an experimental comparison with a small set of labeled videos, not an independent assessment from a coach.',
  'Camera position, clothing, occlusion, and different paddlers can change the estimated movement signals.',
  'The shoulder turn proxy is not a direct measurement of torso rotation. Elbow measurements do not identify the top arm automatically.',
  'A clip may contain more than one technique issue. Review the full stroke and the closest examples before drawing a conclusion.',
];

function node(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}
function safeUrl(url) {
  if (!url) return '';
  try {
    const parsed = new URL(url, location.href);
    return parsed.origin === location.origin && ['http:', 'https:'].includes(parsed.protocol) ? parsed.href : '';
  } catch { return ''; }
}
function finite(value) { return typeof value === 'number' && Number.isFinite(value); }
function percent(value) { return finite(value) ? `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%` : '—'; }
function duration(seconds) {
  if (!finite(seconds)) return '—';
  return `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;
}
function categoryFor(clip) {
  return categories.find((item) => item.key === clip.category) || categories.find((item) => item.label.toLowerCase() === String(clip.label).toLowerCase()) || categories[0];
}
function modelReady() { return state.dataset?.model?.status === 'ready'; }
function setButtons() {
  $('analyze-button').disabled = state.busy || !state.source || !modelReady();
  $('clear-source').disabled = state.busy;
  $('file-input').disabled = state.busy;
  $('dropzone').setAttribute('aria-disabled', String(state.busy));
  $('analyze-button').firstElementChild.textContent = state.busy ? 'Analyzing movement…' : modelReady() ? 'Analyze technique' : 'Preparing reference model…';
}
function switchView(view, updateHash = true) {
  if (!['analyze', 'library', 'model'].includes(view)) view = 'analyze';
  document.querySelectorAll('.view').forEach((el) => { el.hidden = el.id !== `view-${view}`; });
  document.querySelectorAll('[data-view]').forEach((el) => {
    const active = el.dataset.view === view;
    el.classList.toggle('active', active);
    active ? el.setAttribute('aria-current', 'page') : el.removeAttribute('aria-current');
  });
  $('page-breadcrumb').textContent = { analyze: 'Analyze technique', library: 'Reference library', model: 'About the model' }[view];
  if (updateHash) history.replaceState(null, '', `#${view}`);
  window.scrollTo({ top: 0, behavior: 'instant' });
}
document.querySelectorAll('[data-view]').forEach((button) => button.addEventListener('click', () => switchView(button.dataset.view)));
window.addEventListener('hashchange', () => switchView(location.hash.slice(1), false));
$('choose-reference').addEventListener('click', () => switchView('library'));
$('open-library').addEventListener('click', () => switchView('library'));

async function api(path, options = {}) {
  let response;
  try { response = await fetch(path, { ...options, cache: 'no-store' }); }
  catch { throw new Error('Cannot reach the app server. Check that it is running and that you are connected.'); }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    let message = body.detail || body.error || `The server returned an error (${response.status}).`;
    if (typeof message !== 'string') message = 'The server could not process this request. Please try another video.';
    throw new Error(message);
  }
  return body;
}

async function loadDataset() {
  try {
    state.dataset = await api('/api/dataset');
    $('connection-error').hidden = true;
    const clips = state.dataset.clips || [];
    $('nav-count').textContent = clips.length;
    $('library-total').textContent = `${clips.length} CLIPS`;
    $('model-clip-count').textContent = String(state.dataset.model?.training_clips ?? clips.length).padStart(2, '0');
    const ready = modelReady();
    $('model-status-text').textContent = ready ? 'Reference model ready' : 'Preparing reference model';
    $('model-status-dot').parentElement.classList.toggle('ready', ready);
    renderPatterns(); renderLibrary(); renderModel(); setButtons();
    if (!ready) {
      clearTimeout(state.modelRefresh);
      state.modelRefresh = setTimeout(loadDataset, 7000);
    }
    if (!state.source && !state.result && clips.length) {
      const first = clips.find((clip) => clip.category === 'good') || clips[0];
      selectReference(first, false);
    }
  } catch (error) {
    $('connection-error-text').textContent = error.message;
    $('connection-error').hidden = false;
    $('model-status-text').textContent = 'Server unavailable';
    $('model-status-dot').parentElement.classList.remove('ready');
    renderPatterns();
    if (!state.dataset) { renderLibrary(); renderModel(); }
  }
}
$('retry-load').addEventListener('click', loadDataset);

function renderPatterns() {
  const container = $('pattern-cards'); container.replaceChildren();
  categories.forEach((category) => {
    const button = node('button', `pattern-card ${category.key}`);
    const copy = node('div', 'pattern-copy');
    copy.append(node('h3', '', category.label), node('p', '', category.description));
    const count = state.dataset?.model?.counts?.[category.key] ?? state.dataset?.clips?.filter((clip) => clip.category === category.key).length;
    copy.append(node('small', '', `${count ?? '—'} LABELED EXAMPLES`));
    button.append(node('span', 'pattern-symbol', category.symbol), copy, node('span', 'pattern-arrow', '↗'));
    button.addEventListener('click', () => { setFilter(category.key); switchView('library'); });
    container.append(button);
  });
}
function referenceCard(clip, result = false) {
  const category = categoryFor(clip);
  const button = node('button', 'reference-card');
  button.setAttribute('aria-label', `Review ${clip.name || category.label}`);
  const visual = node('div', 'reference-image');
  const imageUrl = safeUrl(clip.thumbnail_url);
  if (imageUrl) {
    const img = node('img'); img.src = imageUrl; img.alt = ''; img.loading = 'lazy';
    img.addEventListener('error', () => { img.remove(); visual.prepend(node('span', 'reference-image-placeholder', '↗')); });
    visual.append(img);
  } else visual.append(node('span', 'reference-image-placeholder', '↗'));
  visual.append(node('span', 'reference-play', '▷'));
  if (finite(clip.duration)) visual.append(node('span', 'duration', duration(clip.duration)));
  const meta = node('div', 'reference-meta');
  const title = node('h3', '', clip.name || 'Reference clip'); title.append(node('span', '', '↗'));
  meta.append(node('div', `category-label ${category.key}`, clip.label || category.label), title);
  if (result) meta.append(node('p', '', 'Open and compare the movement'));
  button.append(visual, meta);
  button.addEventListener('click', () => {
    if (state.busy) return;
    const fullClip = state.dataset?.clips?.find((item) => item.id === clip.id) || clip;
    if (result) { openComparison(fullClip); return; }
    selectReference(fullClip); switchView('analyze');
  });
  return button;
}
function setFilter(filter) {
  state.filter = filter;
  document.querySelectorAll('[data-filter]').forEach((button) => {
    const active = button.dataset.filter === filter;
    button.classList.toggle('active', active); button.setAttribute('aria-pressed', String(active));
  });
  renderLibrary();
}
document.querySelectorAll('[data-filter]').forEach((button) => button.addEventListener('click', () => setFilter(button.dataset.filter)));
function renderLibrary() {
  const clips = state.dataset?.clips || [];
  const visible = clips.filter((clip) => state.filter === 'all' || clip.category === state.filter);
  $('library-grid').replaceChildren(...visible.map((clip) => referenceCard(clip)));
  $('library-count').textContent = `${visible.length} EXAMPLES`;
  $('library-empty').hidden = visible.length > 0;
  $('library-empty').textContent = state.dataset?.reference_library_available === false
    ? 'Reference videos are available in the local edition. You can still upload a clip here and compare it with the trained movement patterns.'
    : 'No reference clips are available yet.';
}

function openComparison(clip) {
  const original = $('main-video');
  original.pause();
  $('compare-source-name').textContent = $('source-name').textContent;
  $('compare-source-video').src = original.currentSrc || original.src;
  $('compare-reference-label').textContent = clip.label || 'LABELED REFERENCE';
  $('compare-reference-name').textContent = clip.name || 'Reference clip';
  $('compare-reference-video').src = safeUrl(clip.video_url);
  $('compare-dialog').showModal();
}
$('close-compare').addEventListener('click', () => $('compare-dialog').close());
$('compare-dialog').addEventListener('close', () => {
  for (const id of ['compare-source-video', 'compare-reference-video']) {
    $(id).pause(); $(id).removeAttribute('src'); $(id).load();
  }
});
$('compare-dialog').addEventListener('click', (event) => {
  if (event.target !== $('compare-dialog')) return;
  const rect = $('compare-dialog').getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) $('compare-dialog').close();
});

function resetResult() {
  state.result = null; $('result-section').hidden = true; $('starter-section').hidden = false;
  $('analysis-error').hidden = true; $('analysis-progress').hidden = true;
  $('pose-control').hidden = true; $('pose-overlay').hidden = true; $('pose-caption').hidden = true; $('show-pose').checked = false;
}
function releaseObjectUrl() {
  if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  state.objectUrl = null;
}
function setVideo(url) {
  const video = $('main-video'); video.pause();
  $('video-empty-error').hidden = true;
  if (url) { video.src = url; video.hidden = false; $('video-placeholder').hidden = true; video.load(); }
  else { video.removeAttribute('src'); video.load(); video.hidden = true; $('video-placeholder').hidden = false; }
}
function selectReference(clip, clearResult = true) {
  if (state.busy) return;
  if (clearResult) resetResult();
  releaseObjectUrl(); state.source = { type: 'reference', clip };
  setVideo(safeUrl(clip.video_url));
  $('main-video').poster = safeUrl(clip.thumbnail_url);
  $('source-name').textContent = clip.name || 'Reference clip';
  $('source-detail').textContent = [clip.label || categoryFor(clip).label, finite(clip.duration) ? duration(clip.duration) : null, 'Labeled reference'].filter(Boolean).join(' · ');
  $('source-badge').textContent = 'REFERENCE CLIP'; $('clear-source').hidden = false; setButtons();
}
function selectFile(file) {
  if (!file || state.busy) return;
  if (!/\.(mov|mp4|m4v|webm)$/i.test(file.name)) {
    $('analysis-error').textContent = 'Choose a MOV, MP4, M4V, or WEBM video.'; $('analysis-error').hidden = false; return;
  }
  if (!file.size) { $('analysis-error').textContent = 'This file is empty. Choose another video.'; $('analysis-error').hidden = false; return; }
  if (file.size > 200 * 1024 * 1024) { $('analysis-error').textContent = 'Choose a video under 200 MB. Trim a longer recording to a clear set of strokes.'; $('analysis-error').hidden = false; return; }
  resetResult(); releaseObjectUrl(); state.source = { type: 'upload', file };
  state.objectUrl = URL.createObjectURL(file); $('main-video').removeAttribute('poster'); setVideo(state.objectUrl);
  $('source-name').textContent = file.name;
  $('source-detail').textContent = `${(file.size / 1024 / 1024).toFixed(1)} MB · Your video`;
  $('source-badge').textContent = 'YOUR VIDEO'; $('clear-source').hidden = false; setButtons();
}
$('file-input').addEventListener('change', (event) => { selectFile(event.target.files[0]); event.target.value = ''; });
$('dropzone').addEventListener('keydown', (event) => {
  if (['Enter', ' '].includes(event.key) && !state.busy) { event.preventDefault(); $('file-input').click(); }
});
['dragenter', 'dragover'].forEach((type) => $('dropzone').addEventListener(type, (event) => { event.preventDefault(); if (!state.busy) $('dropzone').classList.add('dragover'); }));
['dragleave', 'drop'].forEach((type) => $('dropzone').addEventListener(type, (event) => { event.preventDefault(); $('dropzone').classList.remove('dragover'); }));
$('dropzone').addEventListener('drop', (event) => selectFile(event.dataTransfer.files[0]));
$('clear-source').addEventListener('click', () => {
  if (state.busy) return;
  resetResult(); releaseObjectUrl(); state.source = null; setVideo('');
  $('source-name').textContent = 'No video selected'; $('source-detail').textContent = 'MOV, MP4, M4V, or WEBM';
  $('source-badge').textContent = 'SELECT A VIDEO'; $('clear-source').hidden = true; setButtons();
});
$('main-video').addEventListener('error', () => { if ($('main-video').getAttribute('src')) $('video-empty-error').hidden = false; });
$('main-video').addEventListener('loadedmetadata', () => { $('video-empty-error').hidden = true; });

function updateProgress(value, message) {
  const progress = Math.min(100, Math.max(0, finite(value) ? value : 0));
  $('progress-fill').style.width = `${progress}%`; $('progress-percent').textContent = `${Math.round(progress)}%`;
  $('progress-message').textContent = message || 'Reading movement signals…';
}
$('analyze-button').addEventListener('click', async () => {
  if (state.busy || !state.source || !modelReady()) return;
  resetResult(); state.busy = true; setButtons(); $('analysis-progress').hidden = false;
  updateProgress(0, state.source.type === 'upload' ? 'Sending video to the app server…' : 'Preparing the reference clip…');
  try {
    let job;
    if (state.source.type === 'upload') {
      const data = new FormData(); data.append('file', state.source.file);
      job = await api('/api/analyze', { method: 'POST', body: data });
    } else job = await api('/api/analyze-reference', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clip_id: state.source.clip.id }) });
    if (!job.id) throw new Error('The server did not return an analysis job. Please try again.');
    state.job = job.id;
    const deadline = Date.now() + 30 * 60 * 1000;
    while (Date.now() < deadline) {
      const progress = await api(`/api/jobs/${encodeURIComponent(job.id)}`);
      updateProgress(progress.progress, progress.message);
      if (progress.status === 'failed') throw new Error(progress.error || 'This video could not be analyzed. Try a clear clip with one paddler in view.');
      if (progress.status === 'complete') {
        if (!progress.result) throw new Error('The analysis completed without a result. Please try again.');
        state.result = progress.result; renderResult(progress.result); return;
      }
      await new Promise((resolve) => setTimeout(resolve, 1200));
    }
    throw new Error('The analysis is taking longer than expected. The server may still be working; try again after checking the server.');
  } catch (error) {
    $('analysis-error').textContent = error.message; $('analysis-error').hidden = false;
  } finally {
    state.busy = false; state.job = null; $('analysis-progress').hidden = true; setButtons();
  }
});

function renderResult(result) {
  const prediction = result.prediction || {}, metrics = result.metrics || {};
  $('result-section').hidden = false; $('starter-section').hidden = true;
  $('prediction-label').textContent = prediction.label || 'Needs a closer look';
  const review = prediction.status === 'review';
  $('prediction-status').textContent = review ? 'REVIEW NEEDED' : 'MODEL SUGGESTION';
  $('prediction-status').closest('.prediction-card').classList.toggle('review', review);
  $('prediction-reason').textContent = prediction.reason || 'Compare the movement with the examples below.';
  $('known-reference-note').hidden = !result.known_reference;
  $('class-scores').replaceChildren();
  (prediction.scores || []).forEach((score) => {
    const row = node('div', 'score-row'), info = node('div');
    info.append(node('span', '', score.label), node('strong', '', percent(score.score)));
    const track = node('div', 'score-track'), fill = node('div');
    fill.style.width = finite(score.score) ? `${Math.min(1, Math.max(0, score.score)) * 100}%` : '0%';
    track.append(fill); row.append(info, track); $('class-scores').append(row);
  });
  $('metric-coverage').textContent = percent(metrics.coverage);
  $('metric-frames').textContent = finite(metrics.frames_detected) && finite(metrics.frames_analyzed) ? `${metrics.frames_detected} / ${metrics.frames_analyzed} frames with pose` : 'Frames with a usable pose';
  $('metric-duration').textContent = duration(metrics.duration);
  $('metric-left').textContent = finite(metrics.elbow_left_median) ? `${Math.round(metrics.elbow_left_median)}°` : '—';
  $('metric-right').textContent = finite(metrics.elbow_right_median) ? `${Math.round(metrics.elbow_right_median)}°` : '—';
  $('metric-rotation').textContent = finite(metrics.rotation_range) ? metrics.rotation_range.toFixed(2) : '—';
  if (result.video_url && state.source?.type === 'upload') { const url = safeUrl(result.video_url); if (url) { releaseObjectUrl(); setVideo(url); } }
  renderChart(result.timeline || [], metrics.duration);
  $('pose-control').hidden = !(result.timeline || []).some((point) => Array.isArray(point.pose));
  $('show-pose').checked = !$('pose-control').hidden;
  drawPose();
  $('references-heading').hidden = !(result.references || []).length;
  $('result-references').replaceChildren(...(result.references || []).slice(0, 3).map((clip) => referenceCard(clip, true)));
  $('result-limitations').replaceChildren(...(result.limitations?.length ? result.limitations : defaultLimits).map((text) => node('li', '', text)));
  $('result-section').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' });
}

function renderChart(timeline, clipDuration) {
  const container = $('angle-chart'); container.replaceChildren();
  const points = timeline.filter((point) => finite(point.time));
  if (!points.some((point) => finite(point.left_elbow) || finite(point.right_elbow))) {
    container.append(node('div', 'chart-empty', 'There are not enough visible landmarks to plot elbow angles.')); return;
  }
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const width = Math.max(300, Math.min(1000, container.clientWidth - 34)), height = 200, left = 40, right = 15, top = 16, bottom = 33;
  const maxTime = Math.max(...points.map((point) => point.time), finite(clipDuration) ? clipDuration : 0, 1);
  const x = (time) => left + time / maxTime * (width - left - right);
  const y = (angle) => top + (180 - Math.min(180, Math.max(0, angle))) / 180 * (height - top - bottom);
  const add = (tag, attrs, text) => { const el = document.createElementNS(ns, tag); Object.entries(attrs).forEach(([key, value]) => el.setAttribute(key, value)); if (text !== undefined) el.textContent = text; svg.append(el); return el; };
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`); svg.setAttribute('preserveAspectRatio', 'none'); svg.setAttribute('role', 'img');
  add('title', {}, 'Estimated left and right elbow angle across the clip');
  add('desc', {}, 'Two lines show elbow angle in degrees over time. Missing landmarks appear as gaps. Click to seek the video.');
  [0, 60, 120, 180].forEach((angle) => {
    add('line', { x1: left, x2: width - right, y1: y(angle), y2: y(angle), stroke: '#e8ede1', 'stroke-width': '1' });
    add('text', { x: left - 10, y: y(angle) + 3, 'text-anchor': 'end', fill: '#9ba68e', 'font-size': '9', 'font-family': 'monospace' }, `${angle}°`);
  });
  for (let i = 0; i < 6; i++) add('text', { x: x(maxTime * i / 5), y: height - 10, 'text-anchor': i === 0 ? 'start' : i === 5 ? 'end' : 'middle', fill: '#9ba68e', 'font-size': '9', 'font-family': 'monospace' }, `${(maxTime * i / 5).toFixed(1)}s`);
  [['left_elbow', '#6b915e'], ['right_elbow', '#cda66d']].forEach(([key, color]) => {
    let path = '', hasPrevious = false;
    for (const point of points) {
      if (!finite(point[key])) { hasPrevious = false; continue; }
      path += `${hasPrevious ? 'L' : 'M'}${x(point.time).toFixed(2)},${y(point[key]).toFixed(2)} `; hasPrevious = true;
    }
    add('path', { d: path, fill: 'none', stroke: color, 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'vector-effect': 'non-scaling-stroke' });
  });
  svg.addEventListener('click', (event) => {
    const rect = svg.getBoundingClientRect(), px = (event.clientX - rect.left) / rect.width * width;
    const time = Math.max(0, Math.min(maxTime, (px - left) / (width - left - right) * maxTime));
    const video = $('main-video'); if (finite(video.duration)) video.currentTime = Math.min(time, video.duration);
    $('video-stage').scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
  container.append(svg);
}

function renderModel() {
  const model = state.dataset?.model || {}, validation = model.validation || {};
  $('model-accuracy').textContent = percent(validation.accuracy);
  $('validation-method').textContent = validation.method || 'Validation results will appear when the reference model is ready.';
  const target = $('validation-table'); target.replaceChildren();
  const matrix = validation.confusion_matrix;
  if (Array.isArray(matrix) && matrix.length) {
    const labels = validation.labels || categories.map((category) => category.label);
    const table = node('table', 'validation-matrix');
    const caption = node('caption', 'sr-only', 'Validation confusion matrix. Rows are reference labels; columns are predicted labels.'); table.append(caption);
    const header = node('tr'); header.append(node('th', '', 'Labeled ↓ / Predicted →'));
    labels.forEach((label) => { const th = node('th', '', label); th.scope = 'col'; header.append(th); });
    const thead = node('thead'); thead.append(header); table.append(thead);
    const tbody = node('tbody');
    matrix.forEach((row, index) => {
      const tr = node('tr'), th = node('th', '', labels[index] || `Category ${index + 1}`); th.scope = 'row'; tr.append(th);
      row.forEach((value, column) => tr.append(node('td', index === column ? 'diagonal' : '', String(value)))); tbody.append(tr);
    });
    table.append(tbody); target.append(table);
  }
  $('model-limitations').replaceChildren(...(model.limitations?.length ? model.limitations : defaultLimits).map((text) => node('li', '', text)));
}

function drawPose() {
  const canvas = $('pose-overlay'), caption = $('pose-caption'), video = $('main-video');
  if (!$('show-pose').checked || !state.result || !video.videoWidth || video.hidden) {
    canvas.hidden = true; caption.hidden = true; return;
  }
  const timeline = state.result.timeline || [];
  const point = timeline.reduce((nearest, candidate) => !nearest || Math.abs(candidate.time - video.currentTime) < Math.abs(nearest.time - video.currentTime) ? candidate : nearest, null);
  if (!point?.pose || Math.abs(point.time - video.currentTime) > 0.5) { canvas.hidden = true; caption.hidden = true; return; }
  const videoRect = video.getBoundingClientRect(), stageRect = $('video-stage').getBoundingClientRect();
  const ratio = video.videoWidth / video.videoHeight;
  const width = Math.min(videoRect.width, videoRect.height * ratio), height = width / ratio;
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * scale); canvas.height = Math.round(height * scale);
  canvas.style.width = `${width}px`; canvas.style.height = `${height}px`;
  canvas.style.left = `${videoRect.left - stageRect.left + (videoRect.width - width) / 2}px`;
  canvas.style.top = `${videoRect.top - stageRect.top + (videoRect.height - height) / 2}px`;
  const context = canvas.getContext('2d'); context.scale(scale, scale); context.clearRect(0, 0, width, height);
  const good = (index) => Array.isArray(point.pose[index]) && point.pose[index][2] >= 0.35;
  const edges = [[11, 13], [13, 15], [12, 14], [14, 16], [11, 12], [11, 23], [12, 24], [23, 24]];
  context.lineWidth = 2; context.lineCap = 'round'; context.shadowColor = '#122d24'; context.shadowBlur = 4;
  edges.forEach(([a, b]) => {
    if (!good(a) || !good(b)) return;
    const pa = point.pose[a], pb = point.pose[b];
    context.strokeStyle = [12, 14].includes(a) && [14, 16].includes(b) ? '#f2c28a' : '#d2ed9a';
    context.beginPath(); context.moveTo(pa[0] * width, pa[1] * height); context.lineTo(pb[0] * width, pb[1] * height); context.stroke();
  });
  [11, 12, 13, 14, 15, 16, 23, 24].forEach((index) => {
    if (!good(index)) return;
    const p = point.pose[index]; context.fillStyle = [12, 14, 16].includes(index) ? '#f2c28a' : '#d2ed9a';
    context.beginPath(); context.arc(p[0] * width, p[1] * height, 3.5, 0, Math.PI * 2); context.fill();
  });
  canvas.hidden = false; caption.hidden = false; caption.textContent = `SAMPLED POSE · ${point.time.toFixed(1)}s`;
}
$('show-pose').addEventListener('change', drawPose);
['timeupdate', 'seeked', 'loadeddata', 'loadedmetadata', 'resize'].forEach((event) => $('main-video').addEventListener(event, drawPose));
window.addEventListener('resize', () => {
  drawPose();
  if (state.result) renderChart(state.result.timeline || [], state.result.metrics?.duration);
});
$('export-result').addEventListener('click', () => {
  if (!state.result) return;
  const blob = new Blob([JSON.stringify({ exported_at: new Date().toISOString(), source_name: state.source?.file?.name || state.source?.clip?.name || '', ...state.result }, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob), anchor = node('a'); anchor.href = url; anchor.download = `form-review-${new Date().toISOString().slice(0, 10)}.json`;
  document.body.append(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});

if (['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) {
  $('processing-location').textContent = 'Processed locally on this computer';
  $('model-location-note').lastChild.textContent = 'Video processing stays on this computer.';
  $('footer-location').textContent = 'LOCAL ANALYSIS';
}
window.addEventListener('offline', () => {
  $('connection-error-text').textContent = 'You are offline. The interface is available, but analysis needs a connection to the app server.'; $('connection-error').hidden = false;
});
window.addEventListener('online', loadDataset);
let installPrompt;
window.addEventListener('beforeinstallprompt', (event) => { event.preventDefault(); installPrompt = event; $('install-app').hidden = false; });
$('install-app').addEventListener('click', async () => { if (!installPrompt) return; await installPrompt.prompt(); await installPrompt.userChoice; installPrompt = null; $('install-app').hidden = true; });
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
switchView(location.hash.slice(1) || 'analyze', false);
renderPatterns(); renderModel(); setButtons(); loadDataset();
