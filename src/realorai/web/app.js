// Real or AI: a single page with two views, routed on the hash: "" (check a video, recent checks) and "#check-<id>".
{
  const view = document.getElementById('view');
  const healthPill = document.getElementById('health');
  const banner = document.getElementById('banner');
  const STAGES = ['Waiting for a free worker', 'Reading the video', 'Preparing the copy the AI watches', 'Taking still frames', 'Looking at the video', 'Scoring'];
  const VERDICT_TONE = { ai_declared: 'ai', likely_ai: 'ai', unsure: 'unsure', no_signs: 'ok', no_person: 'grey' };
  const LOOK_VERDICT = { ai_generated: ['AI-generated', 'ai'], real: ['Real', 'ok'], cannot_tell: ["Can't tell", 'unsure'] };
  const RATING = { signs_of_ai: 'Signs of AI', looks_natural: 'Looks natural', cannot_tell: "Can't tell" };
  const STATUS_TEXT = { queued: 'Queued', processing: 'Checking', completed: 'Completed', quality_failed: 'Recording not usable', failed: 'Failed' };
  let poll = null;
  let ready = false;

  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const clock = (s) => { if (s == null) return ''; const t = Math.round(s); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`; };
  const span = (a, b) => (b == null || clock(a) === clock(b) ? clock(a) : `${clock(a)}–${clock(b)}`);
  const ago = (iso) => {
    const secs = (Date.now() - new Date(iso).getTime()) / 1000;
    if (secs < 60) return 'just now';
    if (secs < 3600) return `${Math.round(secs / 60)} min ago`;
    if (secs < 86400) return `${Math.round(secs / 3600)} h ago`;
    return new Date(iso).toLocaleDateString();
  };
  async function api(path, options) {
    const res = await fetch(path, options);
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail || detail; } catch { /* not JSON */ }
      throw new Error(detail);
    }
    return res.status === 204 ? null : res.json();
  }

  async function checkHealth() {
    try {
      const h = await api('/health');
      ready = h.ai.ready;
      healthPill.textContent = ready ? 'AI ready' : 'AI not ready';
      healthPill.className = `pill ${ready ? 'ready' : 'notready'}`;
      banner.hidden = ready;
      if (!ready) banner.innerHTML = `<strong>The AI is not ready.</strong> ${esc(h.ai.reason)} <button class="btn ghost" id="recheck" style="margin-left:8px;min-height:32px;padding:4px 12px">Check again</button>`;
      document.getElementById('recheck')?.addEventListener('click', checkHealth);
      document.getElementById('go')?.toggleAttribute('disabled', !ready || !chosen);
    } catch {
      healthPill.textContent = 'Service not reachable';
      healthPill.className = 'pill notready';
    }
  }

  // ---- Home: choose a video, recent checks ----
  let chosen = null;
  function home() {
    view.innerHTML = `
      <h1>Is the person in this video AI-generated?</h1>
      <p class="sub">Upload a video of a person. Gemini looks at the whole video with its sound three times and at six still frames up close; code then combines what it found, with what the file itself says, into a verdict. Every finding points at the moment in the video that shows it.</p>
      <div class="grid">
        <section class="card">
          <h2>Check a video</h2>
          <div class="drop" id="drop">
            <div id="pick">
              <p><strong>Drop a video here</strong></p>
              <p>MP4, MOV, WebM, MKV, M4V or AVI · 1 s to 5 minutes · up to 300 MB</p>
              <p><button class="btn ghost" id="choose" type="button">Choose video</button></p>
            </div>
          </div>
          <input type="file" id="file" accept="video/*,.mkv,.avi" hidden>
          <div class="row spread" style="margin-top:14px">
            <span class="note">The video is analysed by the Gemini API with your key. Everything else stays on this computer.</span>
            <button class="btn" id="go" type="button" disabled>Check the video</button>
          </div>
          <p id="uploadState" class="note" aria-live="polite"></p>
        </section>
        <section class="card">
          <div class="row spread"><h2>Recent checks</h2><span id="count" class="note"></span></div>
          <div id="recent" class="list"><div class="empty">Loading…</div></div>
        </section>
      </div>`;
    const drop = document.getElementById('drop');
    const input = document.getElementById('file');
    const choose = (file) => {
      if (!file) return;
      chosen = file;
      const url = URL.createObjectURL(file);
      document.getElementById('pick').innerHTML = `<div class="chosen"><video src="${url}" controls muted playsinline preload="metadata"></video>
        <div><strong>${esc(file.name)}</strong><br><span class="note">${(file.size / 1e6).toFixed(1)} MB</span><br>
        <button class="btn ghost" id="choose" type="button" style="margin-top:8px">Choose another</button></div></div>`;
      document.getElementById('choose').addEventListener('click', () => input.click());
      document.getElementById('go').disabled = !ready;
    };
    document.getElementById('choose').addEventListener('click', () => input.click());
    input.addEventListener('change', () => { choose(input.files[0]); input.value = ''; });
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('over'));
    drop.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('over'); choose(e.dataTransfer.files[0]); });
    document.getElementById('go').addEventListener('click', upload);
    if (chosen) choose(chosen);
    loadRecent();
  }

  function upload() {
    if (!chosen) return;
    const go = document.getElementById('go');
    const state = document.getElementById('uploadState');
    go.disabled = true;
    const form = new FormData();
    form.append('video', chosen);
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/checks');
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) state.textContent = `Uploading… ${Math.round((e.loaded / e.total) * 100)}%`; };
    xhr.onload = () => {
      let body = {};
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status === 202) { chosen = null; location.hash = `check-${body.id}`; return; }
      state.textContent = body.detail || `Upload failed (${xhr.status}).`;
      go.disabled = false;
    };
    xhr.onerror = () => { state.textContent = 'Upload failed: the service could not be reached.'; go.disabled = false; };
    xhr.send(form);
  }

  async function loadRecent() {
    const box = document.getElementById('recent');
    try {
      const items = await api('/api/checks');
      document.getElementById('count').textContent = items.length ? `${items.length} check${items.length > 1 ? 's' : ''}` : '';
      box.innerHTML = items.length
        ? items.map((c) => `<a class="item" href="#check-${esc(c.id)}"><span class="name" title="${esc(c.fileName)}">${esc(c.fileName)}</span>
            ${c.label ? `<span class="tag ${VERDICT_TONE[c.verdict] || ''}">${esc(c.label)}</span>` : `<span class="tag">${esc(STATUS_TEXT[c.status] || c.status)}</span>`}
            <span class="when">${esc(ago(c.createdAt))}</span></a>`).join('')
        : '<div class="empty">No videos checked yet.</div>';
    } catch (error) {
      box.innerHTML = `<div class="err">${esc(error.message)}</div>`;
    }
  }

  // ---- One check ----
  async function showCheck(id) {
    let check;
    try {
      check = await api(`/api/checks/${encodeURIComponent(id)}`);
    } catch (error) {
      view.innerHTML = `<p><a href="#">← All checks</a></p><div class="err">${esc(error.message)}</div>`;
      return;
    }
    const finished = ['completed', 'quality_failed', 'failed'].includes(check.status);
    const keepVideo = document.querySelector('video.main');
    const playing = keepVideo && keepVideo.dataset.id === id && finished && view.dataset.rendered === `${id}:${check.status}`;
    const fresh = !(view.dataset.rendered || '').startsWith(`${id}:`);
    if (!playing) render(check);
    if (fresh) window.scrollTo(0, 0);
    view.dataset.rendered = `${id}:${check.status}`;
    if (!finished) poll = setTimeout(() => route(), 1500);
  }

  function header(check) {
    return `<p><a href="#">← All checks</a></p>
      <div class="row spread" style="margin-bottom:16px">
        <div><h1>${esc(check.fileName)}</h1><span class="note">${(check.sizeBytes / 1e6).toFixed(1)} MB · uploaded ${esc(new Date(check.createdAt).toLocaleString())}</span></div>
        <div class="row">
          ${['completed', 'quality_failed', 'failed'].includes(check.status) ? '<button class="btn ghost" id="retry">Check again</button><button class="btn danger" id="del">Delete</button>' : ''}
        </div>
      </div>`;
  }

  function render(check) {
    const r = check.result;
    let body = '';
    if (check.status === 'queued' || check.status === 'processing') {
      const at = STAGES.findIndex((s) => (check.stage || '').startsWith(s));
      body = `<section class="card"><h2>Checking the video</h2>
        <p class="note">A check usually takes under a minute for a short clip. You can leave this page; the result will be waiting under Recent checks.</p>
        <ol class="stages">${STAGES.map((s, i) => `<li class="${i < at ? 'done' : i === at ? 'now' : ''}">${esc(i === at ? check.stage : s)}</li>`).join('')}</ol></section>`;
    } else if (check.status === 'quality_failed') {
      body = `<div class="err"><strong>This recording can't be checked.</strong><ul>${(r?.problems || [check.error]).map((p) => `<li>${esc(p)}</li>`).join('')}</ul></div>`;
    } else if (check.status === 'failed') {
      const hint = check.errorCode === 'model_unavailable' ? ' Check GOOGLE_API_KEY in the .env file and your quota, then press Check again.' : '';
      body = `<div class="err"><strong>The check failed.</strong> ${esc(check.error)}${esc(hint)}</div>`;
    } else if (r) {
      body = result(check, r);
    }
    view.innerHTML = header(check) + body;
    document.getElementById('retry')?.addEventListener('click', async () => {
      try { await api(`/api/checks/${check.id}/retry`, { method: 'POST' }); route(); } catch (error) { alertBox(error.message); }
    });
    document.getElementById('del')?.addEventListener('click', async () => {
      const del = document.getElementById('del');
      if (del.dataset.armed !== '1') { del.dataset.armed = '1'; del.textContent = 'Press again to delete'; return; }
      try { await api(`/api/checks/${check.id}`, { method: 'DELETE' }); location.hash = ''; } catch (error) { alertBox(error.message); }
    });
    view.querySelectorAll('[data-seek]').forEach((el) => el.addEventListener('click', () => seek(Number(el.dataset.seek))));
  }

  function alertBox(message) {
    const box = document.createElement('div');
    box.className = 'err';
    box.style.marginBottom = '12px';
    box.textContent = message;
    view.prepend(box);
  }

  function seek(seconds) {
    const video = document.querySelector('video.main');
    if (!video) return;
    video.currentTime = Math.max(0, seconds);
    video.play().catch(() => {});
    video.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  function result(check, r) {
    const tone = VERDICT_TONE[r.verdict] || 'grey';
    const v = r.votes || {};
    const score = r.score ?? null;
    const signals = r.signals || {};
    const checks = (r.checks || []).slice().sort((a, b) => ({ signs_of_ai: 0, unclear: 1, looks_natural: 2 })[a.status] - ({ signs_of_ai: 0, unclear: 1, looks_natural: 2 })[b.status]);
    return `
      <section class="verdict ${tone}">
        <div>
          <p class="label">${esc(r.label)}</p>
          <ul>${(r.reasons || []).map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
          ${r.verdict === 'no_signs' ? '<p class="note" style="margin:10px 0 0">No signs of AI is not proof that the video is real: good generators leave few visible traces.</p>' : ''}
        </div>
        ${score == null ? '' : `<div class="meter"><div class="num">${score}<small> / 100</small></div><div class="note">Average AI likelihood over ${v.looks} looks</div>
          <div class="bar"><i style="left:${score}%"></i></div><div class="scale"><span>Natural</span><span>AI-generated</span></div></div>`}
      </section>
      <div class="grid" style="margin-top:18px">
        <div class="stack">
          <section class="card">
            <video class="main" data-id="${esc(check.id)}" src="${esc(check.videoUrl)}" controls playsinline preload="metadata"></video>
            ${(r.stills || []).length ? `<div class="stills">${r.stills.map((s) => `<button type="button" data-seek="${s.timeS}" title="Play from ${clock(s.timeS)}"><img src="${esc(s.url)}" alt="Still frame ${s.number} at ${clock(s.timeS)}" loading="lazy">Frame ${s.number} · ${clock(s.timeS)}</button>`).join('')}</div>
            <p class="note" style="margin:6px 0 0">The six still frames the AI looked at up close. Click one to play from there.</p>` : ''}
          </section>
          <section class="card">
            <h2>What each look said</h2>
            ${(r.looks || []).map((l) => `<div class="check"><div class="head"><span class="title">${esc(l.name)}</span>
              ${l.error ? '<span class="tag">Failed</span>' : `<span class="tag ${(LOOK_VERDICT[l.verdict] || [])[1] || ''}">${esc((LOOK_VERDICT[l.verdict] || [l.verdict])[0])} · ${l.aiLikelihood}/100</span>`}</div>
              <div class="votes">${esc(l.error || l.summary)}</div></div>`).join('')}
          </section>
          <section class="card">
            <h2>What the file says</h2>
            ${signals.declaredAi ? `<div class="err" style="margin-bottom:10px">${(signals.declaredBy || []).map(esc).join('<br>')}</div>` : ''}
            <ul style="margin:0;padding-left:18px">${(signals.context || []).map((x) => `<li class="note">${esc(x)}</li>`).join('')}</ul>
            <details style="margin-top:10px"><summary>Technical details</summary>
              <dl class="kv" style="margin-top:8px">
                <dt>Model</dt><dd>${esc(r.model)}</dd>
                <dt>Video</dt><dd>${esc(r.video?.width)}×${esc(r.video?.height)}, ${esc(r.video?.fps)} fps, ${esc((r.video?.duration_s ?? 0).toFixed(1))} s, ${esc(r.video?.video_codec)}${r.video?.has_audio ? ` + ${esc(r.video.audio_codec)}` : ', no sound'}</dd>
                <dt>Watched at</dt><dd>${esc(r.proxy?.fps)} frames a second</dd>
                <dt>Tokens</dt><dd>${esc((r.usage || []).reduce((n, u) => n + (u.promptTokens || 0), 0).toLocaleString())} in, ${esc((r.usage || []).reduce((n, u) => n + (u.outputTokens || 0), 0).toLocaleString())} out, ${esc((r.usage || []).length)} calls</dd>
                <dt>Took</dt><dd>${esc(((r.timings?.totalMs || 0) / 1000).toFixed(0))} s</dd>
                <dt>Prompts</dt><dd>${esc(Object.values(r.prompts || {}).join(', '))}</dd>
              </dl></details>
          </section>
        </div>
        <section class="card">
          <h2>The checks</h2>
          <p class="note" style="margin-top:-6px">A check counts as signs of AI when at least two looks found them and more looks found them than found it natural.</p>
          ${checks.map((c) => `<div class="check">
            <div class="head"><span class="title">${esc(c.title)}</span><span class="tag ${c.status}">${esc(c.statusLabel)}</span></div>
            <div class="votes">${c.signs} of ${c.looks} looks saw signs of AI, ${c.natural} found it natural${c.uncertain && c.status !== 'unclear' ? ' · the looks disagree' : ''}</div>
            ${(c.evidence || []).map((e) => `<button type="button" class="chip" data-seek="${e.startS}" title="${esc(e.look)}">${esc(span(e.startS, e.endS))}</button>`).join('')}
            <details><summary>What the looks saw</summary><ul class="answers">${(c.answers || []).map((a) => `<li><b>${esc(a.look)}</b> · <span class="tag ${a.rating}">${esc(RATING[a.rating] || a.rating)}</span>${a.startS != null ? ` <button type="button" class="chip" data-seek="${a.startS}">${esc(span(a.startS, a.endS))}</button>` : ''}<br>${esc(a.observation || '—')}</li>`).join('')}</ul></details>
          </div>`).join('')}
        </section>
      </div>`;
  }

  function route() {
    clearTimeout(poll);
    const match = location.hash.match(/^#check-([0-9a-f]{16})$/);
    if (match) showCheck(match[1]);
    else { delete view.dataset.rendered; home(); window.scrollTo(0, 0); }
  }

  window.addEventListener('hashchange', route);
  checkHealth();
  setInterval(checkHealth, 15000);
  route();
}
