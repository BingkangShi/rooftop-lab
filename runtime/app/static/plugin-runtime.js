/* Non-blocking DSH Sidebar-Page Plugin Runtime inspector & sidebar annotator. */
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  let kernelSnapshot = null;
  let inflight = null;
  let activeView = 'overview';

  function annotateSidebar(plugins) {
    if (!Array.isArray(plugins) || typeof document.querySelectorAll !== 'function') return;
    const byView = new Map(plugins.map(p => [p.sidebar_view, p]));
    document.querySelectorAll('aside.sidebar .nav-item[data-view]').forEach(btn => {
      const view = btn.getAttribute('data-view');
      const p = byView.get(view);
      if (!p) return;
      btn.setAttribute('data-plugin-id', p.id);
      btn.setAttribute('data-plugin-workers', String(p.thread_workers || 0));
    });
  }

  function renderPanel(snapshot) {
    if (!snapshot || typeof document.getElementById !== 'function') return;
    const host = document.getElementById('apiusageRuntimeMount') || document.getElementById('backendsettingsView');
    if (!host) return;

    let details = document.getElementById('pluginRuntimePanel');
    if (!details) {
      details = document.createElement('details');
      details.id = 'pluginRuntimePanel';
      details.className = 'panel sync-panel settings-content plugin-runtime-panel';
      details.open = true;
      host.appendChild(details);
    }

    const pool = snapshot.process_pool || {};
    const poolBadge = pool.started
      ? `运行中（spawn × ${pool.max_workers || 0} 进程 · 已完成 ${pool.completed || 0} 次）`
      : (pool.enabled ? `按需就绪（上限 ${pool.max_workers || 0} 进程）` : '测试隔离模式');

    const rowsHtml = (snapshot.plugins || []).map(p => {
      const subs = (p.sub_units || []).map(s => `${esc(s.name)} (${s.workers})`).join('、') || '—';
      const tel = p.telemetry || {};
      const procText = p.process_offload ? '是 (spawn 进程池)' : '纯线程隔离';
      return `<tr>
        <td><code>${esc(p.directory || ('plugins/' + p.id))}</code></td>
        <td><strong>${esc(p.name)}</strong> <small>(<code>${esc(p.sidebar_view)}</code>)</small></td>
        <td>${Number(p.thread_workers || 0)} 主 + ${Number(p.subunit_workers || 0)} 子线程</td>
        <td>${esc(procText)}</td>
        <td>${subs}</td>
        <td>${Number(tel.calls || 0)} 次 / ${Number(tel.avg_ms || 0).toFixed(1)} ms</td>
      </tr>`;
    }).join('');

    details.innerHTML = `
      <summary><strong>RoofTop Lab 并行内核状态（多线程 + 多进程隔离）</strong></summary>
      <p class="muted" style="margin:8px 0 12px;">
        内核架构：<code>${esc(snapshot.architecture)}</code> ·
        插件总数：<strong>${Number(snapshot.total_plugins || 0)}</strong> ·
        插件主线程上限：<strong>${Number(snapshot.total_thread_workers || 0)}</strong> ·
        页面子单元线程上限：<strong>${Number(snapshot.total_subunit_workers || 0)}</strong> ·
        CPU 多进程池：<strong>${esc(poolBadge)}</strong>
      </p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>插件目录</th>
              <th>对应侧栏</th>
              <th>线程池</th>
              <th>多进程加速</th>
              <th>页面内并行子单元</th>
              <th>累计调用 / 平均耗时</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
  }

  async function refreshPluginStatus() {
    if (inflight) return inflight;
    if (typeof fetch !== 'function') return null;
    inflight = (async () => {
      try {
        const res = await fetch('/api/plugins', { headers: { 'Accept': 'application/json' } });
        if (!res.ok) return null;
        const data = await res.json();
        kernelSnapshot = data;
        annotateSidebar(data.plugins);
        renderPanel(data);
        return data;
      } catch (_err) {
        return null;
      } finally {
        inflight = null;
      }
    })();
    return inflight;
  }

  function scheduleNonBlockingRefresh() {
    const runner = () => { refreshPluginStatus(); };
    if (typeof window !== 'undefined' && typeof window.requestIdleCallback === 'function') {
      window.requestIdleCallback(runner, { timeout: 1200 });
    } else {
      setTimeout(runner, 0);
    }
  }

  if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('click', ev => {
      const btn = ev.target?.closest?.('aside.sidebar .nav-item[data-view]');
      if (!btn) return;
      const nextView = btn.getAttribute('data-view') || '';
      if (nextView) activeView = nextView;
      if (nextView === 'settings') {
        scheduleNonBlockingRefresh();
      }
    }, { passive: true });

    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', scheduleNonBlockingRefresh, { once: true });
    } else {
      scheduleNonBlockingRefresh();
    }
  }

  if (typeof window !== 'undefined') {
    window.rooftopPluginRuntime = {
      refresh: refreshPluginStatus,
      snapshot: () => kernelSnapshot,
      activeView: () => activeView,
    };
  }
})();
