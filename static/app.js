const state = {
  presets: [],
  activePresetId: null,
  lastResult: null,
  sevFilter: 'all',
};

const els = {
  storageStatus: document.getElementById('storageStatus'),
  motionToggle: document.getElementById('motionToggle'),
  verdictStamp: document.getElementById('verdictStamp'),
  healthScore: document.getElementById('healthScore'),
  verdictMeta: document.getElementById('verdictMeta'),
  kpiExec: document.getElementById('kpiExec'),
  kpiHit: document.getElementById('kpiHit'),
  kpiCrit: document.getElementById('kpiCrit'),
  kpiWarn: document.getElementById('kpiWarn'),
  presetCount: document.getElementById('presetCount'),
  presetList: document.getElementById('presetList'),
  queryLabel: document.getElementById('queryLabel'),
  diagnoseBtn: document.getElementById('diagnoseBtn'),
  editorRunBtn: document.getElementById('editorRunBtn'),
  inputSql: document.getElementById('inputSql'),
  inputPlan: document.getElementById('inputPlan'),
  editorError: document.getElementById('editorError'),
  findingsList: document.getElementById('findingsList'),
  treeBody: document.getElementById('treeBody'),
  remediationSql: document.getElementById('remediationSql'),
  copySqlBtn: document.getElementById('copySqlBtn'),
  historyBody: document.getElementById('historyBody'),
  refreshHistoryBtn: document.getElementById('refreshHistoryBtn'),
  countFindings: document.getElementById('countFindings'),
  countNodes: document.getElementById('countNodes'),
  countHistory: document.getElementById('countHistory'),
};

function esc(val) {
  return String(val ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function setTab(tab) {
  document.querySelectorAll('.tab-btn').forEach((btn) => {
    const active = btn.dataset.tab === tab;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', String(active));
  });
  document.querySelectorAll('.tab-panel').forEach((panel) => {
    panel.classList.toggle('active', panel.id === `panel-${tab}`);
  });
}

function renderPresets() {
  els.presetCount.textContent = `${state.presets.length} presets`;
  els.presetList.innerHTML = state.presets
    .map(
      (p) => `
      <button type="button" class="preset-item ${p.id === state.activePresetId ? 'active' : ''}" data-id="${esc(p.id)}">
        <span class="preset-name">${esc(p.label)}</span>
        <span class="preset-desc">${esc(p.summary)}</span>
      </button>`
    )
    .join('');

  els.presetList.querySelectorAll('.preset-item').forEach((btn) => {
    btn.addEventListener('click', () => {
      const preset = state.presets.find((x) => x.id === btn.dataset.id);
      if (preset) selectPreset(preset, true);
    });
  });
}

function selectPreset(preset, autoRun) {
  state.activePresetId = preset.id;
  els.queryLabel.value = preset.label;
  els.inputSql.value = preset.sqlSnippet;
  els.inputPlan.value = preset.planJson;
  els.editorError.hidden = true;
  renderPresets();
  if (autoRun) runDiagnosis();
}

function renderDiagnosis(res) {
  state.lastResult = res;

  els.verdictStamp.textContent = res.verdict;
  els.verdictStamp.className = 'verdict-stamp';
  if (res.verdict === 'CRITICAL_SLOW') els.verdictStamp.classList.add('verdict-crit');
  else if (res.verdict === 'NEEDS_TUNING') els.verdictStamp.classList.add('verdict-warn');
  else els.verdictStamp.classList.add('verdict-safe');

  els.healthScore.textContent = `${res.healthScore}/100`;
  els.verdictMeta.textContent = `${res.queryLabel} (${res.metrics.totalNodes} operators, planning ${res.metrics.planningMs} ms)`;
  els.kpiExec.textContent = `${res.metrics.executionMs} ms`;
  els.kpiHit.textContent = `${res.metrics.bufferHitPct}%`;
  els.kpiCrit.textContent = res.metrics.criticalCount;
  els.kpiWarn.textContent = res.metrics.warningCount;

  els.countFindings.textContent = res.findings.length;
  els.countNodes.textContent = res.nodes.length;
  els.remediationSql.textContent = res.remediationSql;

  renderFindings();
  renderTree(res.nodes);
}

function renderFindings() {
  const res = state.lastResult;
  if (!res) return;

  const rows =
    state.sevFilter === 'all'
      ? res.findings
      : res.findings.filter((f) => f.severity === state.sevFilter);

  if (!rows.length) {
    els.findingsList.innerHTML = `
      <div class="empty-box">
        <strong>No bottlenecks in this view</strong>
        Execution operators and buffer metrics look healthy.
      </div>`;
    return;
  }

  els.findingsList.innerHTML = rows
    .map(
      (f) => `
      <div class="finding-row">
        <div class="finding-left">
          <span class="status-tag tag-${esc(f.severity)}">${esc(f.severity)}</span>
        </div>
        <div class="finding-body">
          <div class="finding-top">
            <span class="finding-rule">${esc(f.rule)}</span>
            <span class="finding-target">${esc(f.nodeType)} on ${esc(f.relation)}</span>
            <span class="finding-metric">${esc(f.metric)}</span>
          </div>
          <p class="finding-impact">${esc(f.impact)}</p>
          <p class="finding-fix">Recommendation: ${esc(f.remediation)}</p>
          ${f.suggestedSql ? `<pre class="finding-sql">${esc(f.suggestedSql)}</pre>` : ''}
        </div>
      </div>`
    )
    .join('');
}

function renderTree(nodes) {
  els.treeBody.innerHTML = nodes
    .map((n) => {
      const indent = '&nbsp;&nbsp;&nbsp;'.repeat(n.depth);
      const prefix = n.depth > 0 ? '└ ' : '';
      const fillCls = n.status === 'critical' ? 'fill-crit' : n.status === 'warning' ? 'fill-warn' : '';
      const widthPct = Math.min(100, Math.max(2, n.timeSharePct));
      return `
        <tr>
          <td class="mono">${indent}${prefix}<strong>${esc(n.nodeType)}</strong></td>
          <td class="mono">${esc(n.relation)}</td>
          <td class="mono">${n.exclusiveMs.toFixed(2)} ms</td>
          <td class="mono">
            <span class="share-bar"><span class="share-fill ${fillCls}" style="width:${widthPct}%"></span></span>${n.timeSharePct}%
          </td>
          <td class="mono">${n.planRows.toLocaleString()} / ${n.actualRows.toLocaleString()} (${n.estimateDriftX}x)</td>
          <td class="mono">${n.actualLoops.toLocaleString()}</td>
          <td><span class="status-tag tag-${esc(n.status)}">${esc(n.extraDetail)}</span></td>
        </tr>`;
    })
    .join('');
}

function renderHistory(rows) {
  els.countHistory.textContent = rows.length;
  if (!rows.length) {
    els.historyBody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--ink-3);padding:24px;">No diagnoses recorded yet.</td></tr>`;
    return;
  }

  els.historyBody.innerHTML = rows
    .map((h) => {
      const cls = h.verdict === 'CRITICAL_SLOW' ? 'tag-critical' : h.verdict === 'NEEDS_TUNING' ? 'tag-warning' : 'tag-ok';
      const ts = new Date(h.createdAt).toISOString().replace('T', ' ').slice(0, 19);
      return `
        <tr>
          <td class="mono">${esc(ts)}</td>
          <td>${esc(h.queryLabel)}</td>
          <td><span class="status-tag ${cls}">${esc(h.verdict)}</span></td>
          <td class="mono">${h.healthScore}/100</td>
          <td class="mono">${h.executionMs} ms</td>
          <td class="mono">${h.bufferHitPct}%</td>
          <td class="mono">${h.bottleneckCount}</td>
        </tr>`;
    })
    .join('');
}

async function loadHealth() {
  try {
    const res = await fetch('/api/health');
    const data = await res.json();
    els.storageStatus.textContent =
      data.storageMode === 'postgres'
        ? `Storage: PostgreSQL (${data.schema})`
        : 'Storage: In-memory fallback';
  } catch {
    els.storageStatus.textContent = 'Storage: offline';
  }
}

async function loadHistory() {
  try {
    const res = await fetch('/api/history');
    const data = await res.json();
    renderHistory(data.diagnoses || []);
  } catch (err) {
    console.error('History load failed', err);
  }
}

async function runDiagnosis() {
  els.diagnoseBtn.disabled = true;
  els.editorError.hidden = true;
  try {
    const res = await fetch('/api/diagnose', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        presetId: state.activePresetId || 'custom',
        queryLabel: els.queryLabel.value.trim() || 'Custom Query Plan',
        sqlSnippet: els.inputSql.value,
        planJson: els.inputPlan.value,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      els.editorError.textContent = data.detail || 'Could not parse EXPLAIN JSON.';
      els.editorError.hidden = false;
      setTab('editor');
      return;
    }
    renderDiagnosis(data);
    loadHistory();
  } catch (err) {
    els.editorError.textContent = `Request failed: ${err.message}`;
    els.editorError.hidden = false;
  } finally {
    els.diagnoseBtn.disabled = false;
  }
}

function bindEvents() {
  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => setTab(btn.dataset.tab));
  });

  document.querySelectorAll('#severityFilter .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.sevFilter = btn.dataset.sev;
      document.querySelectorAll('#severityFilter .seg-btn').forEach((b) => {
        b.classList.toggle('active', b === btn);
      });
      renderFindings();
    });
  });

  els.diagnoseBtn.addEventListener('click', runDiagnosis);
  els.editorRunBtn.addEventListener('click', () => {
    setTab('findings');
    runDiagnosis();
  });
  els.refreshHistoryBtn.addEventListener('click', loadHistory);

  els.copySqlBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(els.remediationSql.textContent);
      els.copySqlBtn.textContent = 'Copied';
      setTimeout(() => { els.copySqlBtn.textContent = 'Copy SQL'; }, 1200);
    } catch {
      els.copySqlBtn.textContent = 'Select text';
    }
  });

  els.motionToggle.addEventListener('click', () => {
    const reduced = document.body.classList.toggle('reduced-motion');
    els.motionToggle.textContent = reduced ? 'Motion: Reduced' : 'Motion: On';
    els.motionToggle.setAttribute('aria-pressed', String(reduced));
  });

  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
      e.preventDefault();
      runDiagnosis();
    }
  });
}

async function init() {
  bindEvents();
  await loadHealth();
  const res = await fetch('/api/presets');
  const data = await res.json();
  state.presets = data.presets || [];
  if (state.presets.length > 0) {
    selectPreset(state.presets[0], true);
  } else {
    loadHistory();
  }
}

init();
