(function () {
  /* Client-Side Skills Graph Studio — Instant-Load + Clean Bilingual Tags + Full-Page Editor
   *
   * Highlights:
   * - Startup preload (`window.preloadSkillsHub`) warms the catalog + default graph bundle
   *   so switching to Skills renders in 0ms without waiting.
   * - Strict 4-dimension bilingual badge system (max 1 tag per color):
   *   1. Source: `官方推荐` / `official` (Indigo) vs `本地` / `local` (Emerald)
   *   2. Category: `策略`/`strategy`, `因子`/`factor`, `数据分析`/`data analysis`, `工具类`/`tool`, `通用`/`general` (Blue)
   *   3. Structure: `异构`/`heterogeneous` (Cyan) vs `单节点`/`single-node` (Slate)
   *   4. Topic: Optional 0–1 tag max (Amber), strictly bilingual with zero `skill` jargon
   * - Official skills are read-only until modified; saving a modified node (`Ctrl+S` on Win/Linux, `⌘S` on Mac)
   *   performs Copy-on-Save to create a local Skill without touching the official baseline.
   * - Folder-only import (`Folder Name = Skill Name`, root `SKILL.md` required) + editable tags on local Skills.
   * - Full-viewport editor mode (`.remote-skills.is-editing`) maximizing editing canvas across `#skillsView`.
   */
  const skState = {
    allItems: [],
    filteredItems: [],
    counts: {},
    domains: null,
    graphCache: new Map(),
    inflightPromise: null,
    lastLoadedAt: 0,
    loading: false,
    error: null,
  };

  let activeCategory = 'all';
  let hubSearch = '';
  let activeSkillUid = null;
  let activeGraphBundle = null; // { skill, graph, default_file }
  let selectedNodePath = null;
  let activeFileState = null; // { path, ext, editable, readonly_reason, content, size }
  let activeFileBaselineContent = '';
  let detailViewMode = 'graph'; // 'graph' | 'editor'
  let editorDirty = false;
  let previewMode = false;

  const esc = v => String(v ?? '').replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  const $ = id => document.getElementById(id);

  const isEn = () => (window.RoofTopI18n && typeof window.RoofTopI18n.isEn === 'function')
    ? Boolean(window.RoofTopI18n.isEn())
    : String(document.documentElement?.lang || '').toLowerCase().startsWith('en');
  const trSkillText = raw => {
    const s = String(raw ?? '');
    if (!s || !isEn()) return s;
    return typeof window.RoofTopI18n?.translateText === 'function' ? window.RoofTopI18n.translateText(s) : s;
  };

  const IS_MAC = typeof navigator !== 'undefined' && (
    /Mac|iPod|iPhone|iPad/i.test(navigator.platform || '')
    || /Macintosh|Mac OS X/i.test(navigator.userAgent || '')
  );
  const SAVE_KEY_LABEL = IS_MAC ? '⌘S' : 'Ctrl+S';
  const isSaveKeyEvent = ev => IS_MAC
    ? Boolean(ev && ev.metaKey && !ev.ctrlKey && !ev.altKey && String(ev.key || '').toLowerCase() === 's')
    : Boolean(ev && ev.ctrlKey && !ev.metaKey && !ev.altKey && String(ev.key || '').toLowerCase() === 's');
  const saveButtonLabel = () => isEn() ? `Save (${SAVE_KEY_LABEL})` : `保存 (${SAVE_KEY_LABEL})`;

  /* ===================== Strict Bilingual Tag System (Max 1 per Color) ===================== */
  const CATEGORY_META = {
    strategy_skill: { zh: '策略', en: 'strategy' },
    factor_skill: { zh: '因子', en: 'factor' },
    data_analysis_skill: { zh: '数据分析', en: 'data analysis' },
    tool_skill: { zh: '工具类', en: 'tool' },
    general_skill: { zh: '通用', en: 'general' },
  };

  const TOPIC_PRESETS = [
    { zh: '数据质检', en: 'data quality' },
    { zh: '投研写作', en: 'research writing' },
    { zh: '财报排雷', en: 'financial audit' },
    { zh: '研报摘要', en: 'report summary' },
    { zh: '量价诊断', en: 'price-volume' },
    { zh: '波动率检测', en: 'volatility' },
    { zh: '跨资产风险', en: 'cross-asset' },
    { zh: '流动性预警', en: 'liquidity' },
    { zh: '趋势跟踪', en: 'trend following' },
    { zh: '均值回归', en: 'mean reversion' },
    { zh: '红利低波', en: 'dividend low-vol' },
    { zh: '资产配置', en: 'asset allocation' },
    { zh: '事件驱动', en: 'event-driven' },
    { zh: '风险控制', en: 'risk control' },
    { zh: '估值选股', en: 'valuation' },
    { zh: '宏观对冲', en: 'macro hedge' },
    { zh: '动量轮动', en: 'momentum' },
  ];

  const TOPIC_ZH_TO_EN = Object.fromEntries(TOPIC_PRESETS.map(p => [p.zh, p.en]));
  const TOPIC_EN_TO_ZH = Object.fromEntries(TOPIC_PRESETS.map(p => [p.en.toLowerCase(), p.zh]));

  const DA_SLUG_FALLBACK_TOPIC = {
    'da-ma60-pinbar-vs-breakdown': '量价诊断',
    'da-60d-resistance-double-top': '量价诊断',
    'da-three-band-cost-overheat': '量价诊断',
    'da-chip-divergence-nonparam': '量价诊断',
    'da-cusum-volatility-changepoint': '波动率检测',
    'da-cross-asset-tail-contagion': '跨资产风险',
    'da-liquidity-drain-tail-contagion': '流动性预警',
  };

  const BANNED_TOPIC_TAGS = new Set([
    'data_analysis_skill',
    'quantitative_diagnostics',
    'strategy_skill',
    'factor_skill',
    'tool_skill',
    'general_skill',
    'heterogeneous_skill',
    'single_skill',
    'other_skill',
    'project_skill',
    'creator_skill',
    'my_skill',
    '工具类',
    '工具',
    '策略',
    '因子',
    '数据处理',
    '数据分析',
    '通用',
    '官方推荐',
    '官方',
    '本地',
    'official',
    'local',
    'user',
    'private',
    'service',
    'infra',
    'strategy',
    'factor',
    'data analysis',
    'data-analysis',
    'tool',
    'tools',
    'general',
    'heterogeneous',
    'single-node',
    'single',
    '异构',
    '单节点',
  ]);

  const CJK_RE = /[\u4e00-\u9fff]/;

  const ZH_KEYWORD_FALLBACK_EN = [
    ['轮动', 'rotation'],
    ['套利', 'arbitrage'],
    ['择时', 'timing'],
    ['选股', 'selection'],
    ['回撤', 'drawdown'],
    ['基本面', 'fundamental'],
    ['量化', 'quant'],
    ['债', 'bond'],
    ['期权', 'options'],
    ['情绪', 'sentiment'],
    ['高频', 'high-freq'],
    ['价值', 'value'],
    ['成长', 'growth'],
    ['动量', 'momentum'],
    ['波动', 'volatility'],
    ['流动性', 'liquidity'],
    ['风险', 'risk'],
    ['宏观', 'macro'],
    ['红利', 'dividend'],
    ['财报', 'financial'],
    ['研报', 'research'],
    ['数据', 'data'],
  ];

  const EN_KEYWORD_FALLBACK_ZH = [
    ['alpha', '超额收益'],
    ['beta', '市场暴露'],
    ['rotation', '风格轮动'],
    ['arbitrage', '套利策略'],
    ['timing', '择时信号'],
    ['value', '价值选股'],
    ['growth', '成长选股'],
    ['quality', '质量选股'],
    ['momentum', '动量轮动'],
    ['volatility', '波动率检测'],
    ['liquidity', '流动性预警'],
    ['macro', '宏观对冲'],
    ['risk', '风险控制'],
    ['dividend', '红利低波'],
    ['event', '事件驱动'],
    ['custom', '自定义'],
  ];

  function isSkillCreatorAllowed(s) {
    const cat = String(s?.category || '').toLowerCase();
    const slug = String(s?.base_slug || s?.id || '').toLowerCase();
    return cat.includes('skill_creator') || cat.includes('skill-creator')
      || slug.includes('skill_creator') || slug.includes('skill-creator');
  }

  function isBannedTopicTag(raw, skillObj = null) {
    const t = String(raw || '').trim();
    if (!t) return true;
    const tl = t.toLowerCase();
    if (BANNED_TOPIC_TAGS.has(tl) || tl.startsWith('-') || t.includes('域')) return true;
    if (/三表核验|结论表达|时序口径|证据提取/.test(t)) return true;
    if (tl.includes('skill') && !isSkillCreatorAllowed(skillObj)) return true;
    return false;
  }

  function normalizeSkillTopicList(s) {
    const rawArr = Array.isArray(s?.tags) ? s.tags : [];
    const cleaned = [];
    for (const item of rawArr) {
      const t = String(item || '').trim();
      if (!t || isBannedTopicTag(t, s)) continue;
      cleaned.push(t);
      if (cleaned.length >= 1) break;
    }
    if (!cleaned.length && (s?.domain === 'official' || s?.domain === 'service')) {
      const fb = DA_SLUG_FALLBACK_TOPIC[String(s?.base_slug || '')];
      if (fb) cleaned.push(fb);
    }
    return cleaned.slice(0, 1);
  }

  function resolveTopicDisplayLabel(s) {
    const list = normalizeSkillTopicList(s);
    if (!list.length) return '';
    const raw = list[0];
    const enMode = isEn();
    if (enMode) {
      const customEn = String(s?.tag_en || '').trim();
      if (customEn && !isBannedTopicTag(customEn, s) && !CJK_RE.test(customEn)) {
        return customEn;
      }
      if (TOPIC_ZH_TO_EN[raw]) return TOPIC_ZH_TO_EN[raw];
      if (!CJK_RE.test(raw)) return raw.toLowerCase();
      for (const [zhKw, enKw] of ZH_KEYWORD_FALLBACK_EN) {
        if (raw.includes(zhKw)) return enKw;
      }
      return 'custom';
    }
    const mappedZh = TOPIC_EN_TO_ZH[raw.toLowerCase()];
    if (mappedZh) return mappedZh;
    if (CJK_RE.test(raw)) {
      const cjkClean = raw.replace(/[A-Za-z]+/g, '').replace(/\s{2,}/g, ' ').trim();
      return cjkClean || raw;
    }
    const low = raw.toLowerCase();
    for (const [enKw, zhKw] of EN_KEYWORD_FALLBACK_ZH) {
      if (low.includes(enKw)) return zhKw;
    }
    return '自定义';
  }

  async function getJson(url) {
    const r = await fetch(url);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  async function postJson(url, body) {
    const r = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }

  const badge = (text, tone, dimTitle = '') =>
    `<span class="skill-badge skill-badge-${tone}" data-i18n-skip="1"${dimTitle ? ` title="${esc(dimTitle)}"` : ''}>${esc(text)}</span>`;

  function isLocalSkill(s) {
    return Boolean(s && (s.domain === 'user' || s.domain === 'private' || s.is_mine));
  }

  function domainBadge(s) {
    const en = isEn();
    if (isLocalSkill(s)) {
      return badge(en ? 'local' : '本地', 'user', en ? 'Source' : '来源');
    }
    return badge(en ? 'official' : '官方推荐', 'official', en ? 'Source' : '来源');
  }

  function categoryLabelFor(catKey) {
    const meta = CATEGORY_META[catKey] || CATEGORY_META.general_skill;
    return isEn() ? meta.en : meta.zh;
  }

  function categoryBadge(s) {
    return badge(categoryLabelFor(s?.category), 'origin', isEn() ? 'Category' : '类别');
  }

  function structureBadge(isHetero) {
    const en = isEn();
    if (isHetero) {
      return badge(en ? 'heterogeneous' : '异构', 'hetero', en ? 'Structure' : '结构');
    }
    return badge(en ? 'single-node' : '单节点', 'single', en ? 'Structure' : '结构');
  }

  function topicBadge(s) {
    const lbl = resolveTopicDisplayLabel(s);
    if (!lbl) return '';
    return badge(lbl, 'tag', isEn() ? 'Topic' : '主题');
  }

  function translateBacktestBtnLabel(s) {
    if (!isEn()) return s?.backtest_label || '前往回测';
    if (s?.backtest_route === 'models') return 'Open Strategy Backtest';
    if (s?.backtest_route === 'strategy') return 'Open Factor Backtest';
    if (s?.backtest_route === 'dataskillbt') return 'Open Data Analysis Test';
    return 'Open Backtest';
  }

  function translateNodeRoleLabel(roleLabel) {
    if (!isEn()) return roleLabel || '';
    const map = {
      '单节点 Skill': 'Single-Node Entry',
      '入口文档': 'Entry Document',
      '结构清单': 'Manifest',
      'L1 领域模块': 'L1 Module',
      'L2 规则子技能': 'L2 Sub-Rule',
      '文本说明': 'Text Note',
      '子文档': 'Sub-Document',
      '沙箱校验': 'Verification',
      '算子库': 'Operators',
      '执行代码': 'Executable Code',
      '配置文件': 'Config',
      'JSON 数据': 'JSON Data',
      '只读附件': 'Read-Only Asset',
    };
    return map[roleLabel] || roleLabel || 'Node';
  }

  function translateEdgeLabel(edgeLabel) {
    if (!isEn()) return edgeLabel || '';
    const map = {
      '清单': 'manifest',
      '算子': 'operator',
      '调度': 'dispatch',
      '引用': 'ref',
      '路由': 'route',
      '说明': 'note',
      '规则': 'rule',
      '实现': 'impl',
      '校验': 'verify',
      '包含': 'includes',
    };
    return map[edgeLabel] || edgeLabel || '';
  }

  function splitFilename(name) {
    const str = String(name || '');
    const dot = str.lastIndexOf('.');
    if (dot <= 0 || dot === str.length - 1) return { stem: str, ext: '' };
    return { stem: str.slice(0, dot), ext: str.slice(dot) };
  }

  function formatFilenameHtml(name) {
    const { stem, ext } = splitFilename(name);
    return `<span class="sk-fname" title="${esc(name)}"><span>${esc(stem)}</span>${esc(ext)}</span>`;
  }

  function formatSize(bytes) {
    const n = Number(bytes || 0);
    if (n < 1024) return `${n} B`;
    return `${(n / 1024).toFixed(1)} KB`;
  }

  function simpleMdToHtml(md) {
    const safe = esc(md || '');
    return safe
      .replace(/^### (.+)$/gm, '<h4>$1</h4>')
      .replace(/^## (.+)$/gm, '<h3>$1</h3>')
      .replace(/^# (.+)$/gm, '<h2>$1</h2>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/^- (.+)$/gm, '<li>$1</li>')
      .replace(/\n{2,}/g, '</p><p>')
      .replace(/\n/g, '<br>');
  }

  /* ===================== Native Dialog Helper (Safari light-dismiss fallback) ===================== */
  function attachLightDismissFallback(dialogEl) {
    if (!dialogEl || dialogEl._lightDismissBound) return;
    dialogEl._lightDismissBound = true;
    dialogEl.addEventListener('pointerdown', ev => {
      if (ev.target !== dialogEl) return;
      const rect = dialogEl.getBoundingClientRect();
      const outside = ev.clientX < rect.left || ev.clientX > rect.right || ev.clientY < rect.top || ev.clientY > rect.bottom;
      if (outside) dialogEl.close('backdrop');
    });
    dialogEl.addEventListener('close', () => {
      dialogEl.returnValue = '';
    });
  }

  /* ===================== Interactive Rounded-Corner SVG Skill Graph Renderer ===================== */
  const LAYER_TITLES_ZH = [
    'L0 · 入口',
    'L1 · 清单与子模块',
    'L2 · 规则与算子',
    'L3 · 校验产物',
  ];
  const LAYER_TITLES_EN = [
    'L0 · Entry',
    'L1 · Manifest & Modules',
    'L2 · Rules & Operators',
    'L3 · Verification',
  ];

  function computeGraphLayout(graph) {
    const nodes = Array.isArray(graph?.nodes) ? graph.nodes : [];
    const edges = Array.isArray(graph?.edges) ? graph.edges : [];
    const layerTitles = isEn() ? LAYER_TITLES_EN : LAYER_TITLES_ZH;
    if (!nodes.length) {
      return { width: 760, height: 190, positionedNodes: [], edges: [], layerColumns: [], outerFrame: null };
    }

    if (!graph.is_heterogeneous && nodes.length === 1) {
      const nodeW = 300, nodeH = 92;
      const width = 760, height = 196;
      return {
        width,
        height,
        positionedNodes: [{
          ...nodes[0],
          x: (width - nodeW) / 2,
          y: (height - nodeH) / 2,
          w: nodeW,
          h: nodeH,
        }],
        edges: [],
        layerColumns: [],
        outerFrame: null,
      };
    }

    const byLayer = new Map();
    nodes.forEach(n => {
      const ly = Number(n.layer ?? 1);
      if (!byLayer.has(ly)) byLayer.set(ly, []);
      byLayer.get(ly).push(n);
    });
    const usedLayers = [...byLayer.keys()].sort((a, b) => a - b);
    const nodeW = 198, nodeH = 74, colPadX = 14, colGap = 62, rowGap = 18;
    const frameW = nodeW + colPadX * 2;
    const outerPadX = 28, outerPadTop = 22, outerPadBottom = 22;
    const innerPadX = 18, headerH = 34, layerPadBottom = 14;

    const maxRows = Math.max(...usedLayers.map(ly => byLayer.get(ly).length), 1);
    const colBodyH = maxRows * nodeH + Math.max(0, maxRows - 1) * rowGap;
    const layerBoxH = headerH + colBodyH + layerPadBottom;
    const innerW = usedLayers.length * frameW + Math.max(0, usedLayers.length - 1) * colGap;
    const totalW = Math.max(760, (outerPadX + innerPadX) * 2 + innerW);
    const startX = (totalW - innerW) / 2;
    const outerFrame = {
      x: startX - innerPadX,
      y: outerPadTop,
      w: innerW + innerPadX * 2,
      h: layerBoxH + 28,
    };
    const totalH = Math.max(300, outerFrame.y + outerFrame.h + outerPadBottom);

    const positionedNodes = [];
    const layerColumns = [];
    usedLayers.forEach((ly, colIdx) => {
      const colNodes = byLayer.get(ly);
      const boxX = startX + colIdx * (frameW + colGap);
      const boxY = outerFrame.y + 14;
      const colContentH = colNodes.length * nodeH + Math.max(0, colNodes.length - 1) * rowGap;
      const firstNodeY = boxY + headerH + Math.max(0, (colBodyH - colContentH) / 2);

      layerColumns.push({
        layer: ly,
        title: layerTitles[ly] || `L${ly}`,
        boxX,
        boxY,
        boxW: frameW,
        boxH: layerBoxH,
        titleX: boxX + frameW / 2,
        titleY: boxY + 21,
      });

      colNodes.forEach((n, rIdx) => {
        positionedNodes.push({
          ...n,
          x: boxX + colPadX,
          y: firstNodeY + rIdx * (nodeH + rowGap),
          w: nodeW,
          h: nodeH,
        });
      });
    });

    return { width: totalW, height: totalH, positionedNodes, edges, layerColumns, outerFrame };
  }

  function renderSkillGraphCard(containerEl, graph, selectedPath, onSelectNode) {
    if (!containerEl) return;
    const en = isEn();
    const layout = computeGraphLayout(graph);
    const isSingle = !graph?.is_heterogeneous && (graph?.nodes?.length || 0) <= 1;
    const nodeById = new Map(layout.positionedNodes.map(n => [n.id, n]));
    const markerId = 'skgArrow_hub';

    const outerFrameSvg = layout.outerFrame
      ? `<rect class="skg-hetero-frame" x="${layout.outerFrame.x}" y="${layout.outerFrame.y}" width="${layout.outerFrame.w}" height="${layout.outerFrame.h}" rx="18" ry="18"></rect>`
      : '';

    const layerFramesSvg = layout.layerColumns.map(c =>
      `<g class="skg-layer-group">
        <rect class="skg-layer-frame" x="${c.boxX}" y="${c.boxY}" width="${c.boxW}" height="${c.boxH}" rx="14" ry="14"></rect>
        <text class="skg-layer-title" x="${c.titleX.toFixed(1)}" y="${c.titleY}" text-anchor="middle">${esc(c.title)}</text>
      </g>`
    ).join('');

    const edgeSvg = layout.edges.map(e => {
      const a = nodeById.get(e.source);
      const b = nodeById.get(e.target);
      if (!a || !b) return '';
      const sameCol = Math.abs(a.x - b.x) < 10;
      let pathD = '', lx = 0, ly = 0;
      if (sameCol) {
        const x1 = a.x + a.w, y1 = a.y + a.h / 2;
        const x2 = b.x + b.w, y2 = b.y + b.h / 2;
        const bulge = 28;
        pathD = `M ${x1} ${y1} C ${x1 + bulge} ${y1}, ${x2 + bulge} ${y2}, ${x2} ${y2}`;
        lx = x1 + bulge + 4;
        ly = (y1 + y2) / 2;
      } else {
        const x1 = a.x + a.w, y1 = a.y + a.h / 2;
        const x2 = b.x, y2 = b.y + b.h / 2;
        const dx = Math.max(32, Math.abs(x2 - x1) * 0.48);
        pathD = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
        lx = (x1 + x2) / 2;
        ly = (y1 + y2) / 2 - 5;
      }
      const isActive = selectedPath && (e.source === selectedPath || e.target === selectedPath);
      const cls = `skg-edge-path is-${esc(e.kind || 'flow')}${isActive ? ' is-active' : ''}`;
      const elbl = translateEdgeLabel(e.label);
      return `<g>
        <path class="${cls}" d="${pathD}" marker-end="url(#${markerId})"></path>
        ${elbl ? `<text class="skg-edge-label" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="middle">${esc(elbl)}</text>` : ''}
      </g>`;
    }).join('');

    const nodesSvg = layout.positionedNodes.map(n => {
      const isSel = n.path === selectedPath;
      const toneCls = n.node_kind === 'entry_md' ? 'is-entry' : n.ext === '.txt' ? 'is-txt' : '';
      const editCls = n.editable ? 'is-editable' : 'is-readonly';
      const pillHtml = n.editable
        ? `<span class="skg-node-pill is-edit">${en ? 'Edit ↗' : '点击编辑 ↗'}</span>`
        : `<span class="skg-node-pill is-lock">${en ? 'Read-only' : '只读'}</span>`;
      const extLabel = n.ext ? n.ext.toUpperCase() : 'FILE';
      const corner = isSingle ? 14 : 12;
      const ariaState = n.editable ? (en ? 'editable, click to open editor' : '可编辑，点击进入编辑页') : (en ? 'read-only' : '只读不可编辑');
      return `<g class="skg-node-g ${editCls} ${toneCls}${isSel ? ' is-selected' : ''}" data-skg-node="${esc(n.path)}" tabindex="0" role="button" aria-label="${esc(n.path)} (${esc(ariaState)})">
        <rect class="skg-node-rect" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="${corner}" ry="${corner}"></rect>
        <foreignObject class="skg-node-foreign" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}">
          <div xmlns="http://www.w3.org/1999/xhtml" class="skg-node-box">
            <div class="skg-node-top">
              <span class="skg-node-role">${esc(translateNodeRoleLabel(n.role_label))}</span>
              ${pillHtml}
            </div>
            ${formatFilenameHtml(n.label)}
            <div class="skg-node-foot">
              <span>${esc(n.dir || (en ? 'root' : '根目录'))}</span>
              <span>${esc(extLabel)} · ${esc(formatSize(n.size))}</span>
            </div>
          </div>
        </foreignObject>
        <rect class="skg-node-hit" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="${corner}" ry="${corner}" fill="transparent" pointer-events="all"></rect>
      </g>`;
    }).join('');

    const chipsHtml = layout.positionedNodes.map(n => {
      const isSel = n.path === selectedPath;
      return `<button type="button" class="skill-node-chip${isSel ? ' is-active' : ''}" data-skg-chip="${esc(n.path)}" title="${esc(n.path)}">
        <span>${n.editable ? '✏️' : '🔒'}</span>
        ${formatFilenameHtml(n.label)}
      </button>`;
    }).join('');

    const structureLabel = isSingle
      ? (en ? 'Single-node · 1 node' : '单节点 · 1 个节点')
      : (en
          ? `Heterogeneous · ${layout.positionedNodes.length} nodes · ${graph.editable_node_count || 0} editable`
          : `异构 · ${layout.positionedNodes.length} 个节点 · ${graph.editable_node_count || 0} 个可编辑`);

    containerEl.innerHTML = `<div class="skill-graph-card${isSingle ? ' is-single' : ' is-hetero'}" data-wf-tour="skill-graph" data-i18n-skip="1">
      <div class="skill-graph-toolbar">
        <div class="skill-graph-title-group">
          <strong>${esc(structureLabel)}</strong>
        </div>
        <div class="skill-graph-legend">
          <span><i style="background:#2563eb"></i>${en ? 'Entry SKILL.md' : '入口 SKILL.md'}</span>
          <span><i style="background:#10b981"></i>${en ? '.md / .txt (editable)' : '.md / .txt（可编辑）'}</span>
          <span><i style="background:#94a3b8"></i>${en ? 'Other files (read-only)' : '其他文件（只读）'}</span>
        </div>
        <div class="skill-graph-zoom-controls">
          <button type="button" class="secondary-button" data-skg-zoom="out" aria-label="${en ? 'Zoom out' : '缩小画布'}">－</button>
          <button type="button" class="secondary-button" data-skg-zoom="reset" aria-label="${en ? 'Fit view' : '适应画布'}">${en ? 'Fit' : '适应'}</button>
          <button type="button" class="secondary-button" data-skg-zoom="in" aria-label="${en ? 'Zoom in' : '放大画布'}">＋</button>
        </div>
      </div>
      <div class="skill-graph-stage${isSingle ? ' is-single' : ''}" data-skg-stage>
        <svg class="skill-graph-svg" data-skg-svg viewBox="0 0 ${layout.width} ${layout.height}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(structureLabel)}">
          <defs>
            <marker id="${markerId}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="rgba(100,116,139,0.68)"></path>
            </marker>
          </defs>
          ${outerFrameSvg}
          ${layerFramesSvg}
          ${edgeSvg}
          ${nodesSvg}
        </svg>
      </div>
      ${!isSingle ? `<div class="skill-node-strip" role="group" aria-label="${en ? 'Quick node switcher' : '节点快速切换'}">${chipsHtml}</div>` : ''}
    </div>`;

    const stage = containerEl.querySelector('[data-skg-stage]');
    const svg = containerEl.querySelector('[data-skg-svg]');
    const vb = { x: 0, y: 0, w: layout.width, h: layout.height };
    const applyVb = () => svg && svg.setAttribute('viewBox', `${vb.x.toFixed(1)} ${vb.y.toFixed(1)} ${vb.w.toFixed(1)} ${vb.h.toFixed(1)}`);

    const zoomBy = factor => {
      const nw = Math.max(layout.width * 0.42, Math.min(layout.width * 2.2, vb.w * factor));
      const nh = Math.max(layout.height * 0.42, Math.min(layout.height * 2.2, vb.h * factor));
      vb.x += (vb.w - nw) * 0.5;
      vb.y += (vb.h - nh) * 0.5;
      vb.w = nw;
      vb.h = nh;
      applyVb();
    };
    containerEl.querySelectorAll('[data-skg-zoom]').forEach(btn => {
      btn.onclick = () => {
        const mode = btn.dataset.skgZoom;
        if (mode === 'in') zoomBy(0.84);
        else if (mode === 'out') zoomBy(1.18);
        else { vb.x = 0; vb.y = 0; vb.w = layout.width; vb.h = layout.height; applyVb(); }
      };
    });

    if (stage && svg) {
      let panning = false, startX = 0, startY = 0, origVx = 0, origVy = 0;
      stage.onwheel = ev => {
        ev.preventDefault();
        zoomBy(ev.deltaY > 0 ? 1.1 : 0.9);
      };
      stage.onpointerdown = ev => {
        if (ev.button !== 0 || ev.target.closest('[data-skg-node]')) return;
        panning = true;
        startX = ev.clientX;
        startY = ev.clientY;
        origVx = vb.x;
        origVy = vb.y;
        stage.classList.add('is-panning');
        stage.setPointerCapture?.(ev.pointerId);
      };
      stage.onpointermove = ev => {
        if (!panning) return;
        const rect = stage.getBoundingClientRect();
        vb.x = origVx - ((ev.clientX - startX) / Math.max(rect.width, 1)) * vb.w;
        vb.y = origVy - ((ev.clientY - startY) / Math.max(rect.height, 1)) * vb.h;
        applyVb();
      };
      const stopPan = () => { panning = false; stage.classList.remove('is-panning'); };
      stage.onpointerup = stopPan;
      stage.onpointercancel = stopPan;
    }

    if (svg) {
      svg.onclick = ev => {
        const g = ev.target?.closest?.('[data-skg-node]');
        if (!g) return;
        ev.stopPropagation();
        onSelectNode(g.dataset.skgNode);
      };
    }
    containerEl.querySelectorAll('[data-skg-node]').forEach(g => {
      const path = g.dataset.skgNode;
      g.onkeydown = ev => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          onSelectNode(path);
        }
      };
    });
    containerEl.querySelectorAll('[data-skg-chip]').forEach(btn => {
      btn.onclick = () => onSelectNode(btn.dataset.skgChip);
    });
  }

  /* ===================== Mount Compact Full-Height Shell ===================== */
  function updateStaticLangTexts() {
    const en = isEn();
    const searchEl = $('hubSkillSearch');
    if (searchEl) {
      searchEl.placeholder = en ? 'Search skills by name, category, or tag…' : '搜索 Skill 名称、类别或标签…';
      searchEl.setAttribute('aria-label', en ? 'Search Skills' : '搜索 Skill');
    }
    const catBar = $('skillCatBar');
    if (catBar) {
      catBar.setAttribute('aria-label', en ? 'Filter by source and category' : '按来源与类别筛选');
    }
    const newBtn = $('mySkillNewBtn');
    if (newBtn) newBtn.textContent = en ? '+ New Skill' : '＋ 新建 Skill';
    const impBtn = $('mySkillImportDirBtn');
    if (impBtn) impBtn.textContent = en ? 'Import Folder' : '导入文件夹';
  }

  function syncEditingLayoutClass() {
    const isEdit = detailViewMode === 'editor' && Boolean(activeFileState?.editable);
    const panel = $('remoteSkillsPanel') || $('skillsView')?.querySelector?.('.remote-skills');
    panel?.classList?.toggle?.('is-editing', isEdit);
  }

  function mount() {
    const root = $('skillsView');
    if (!root || root.dataset.mounted === 'v6-clean-bilingual') return;
    root.dataset.mounted = 'v6-clean-bilingual';

    const en = isEn();
    root.innerHTML = `<section id="remoteSkillsPanel" class="panel remote-skills" data-i18n-skip="1">
      <div id="skillPaneMine">
        <div class="my-skill-toolbar">
          <input type="search" id="hubSkillSearch" class="skill-search-input" data-i18n-skip="1" placeholder="${esc(en ? 'Search skills by name, category, or tag…' : '搜索 Skill 名称、类别或标签…')}" aria-label="${esc(en ? 'Search Skills' : '搜索 Skill')}">
          <div id="skillCatBar" class="skill-cat-bar" data-i18n-skip="1" role="group" aria-label="${esc(en ? 'Filter by source and category' : '按来源与类别筛选')}"></div>
          <span id="mySkillState" role="status" class="skill-count-status" data-i18n-skip="1"></span>
          <div class="skill-header-actions" data-i18n-skip="1">
            <button type="button" id="mySkillNewBtn" class="primary-button">${esc(en ? '+ New Skill' : '＋ 新建 Skill')}</button>
            <button type="button" id="mySkillImportDirBtn" class="secondary-button">${esc(en ? 'Import Folder' : '导入文件夹')}</button>
            <input type="file" id="mySkillImportDir" webkitdirectory directory multiple hidden>
          </div>
        </div>
        <div class="remote-skill-layout">
          <div id="mySkillResults" class="remote-skill-results" data-i18n-skip="1"></div>
          <article id="mySkillDetail" class="remote-skill-detail" data-i18n-skip="1"></article>
        </div>
      </div>

      <dialog id="skillActionDialog" class="skill-modal-dialog" closedby="any" aria-labelledby="skillDialogTitle" data-i18n-skip="1">
        <div class="skill-modal-inner" id="skillDialogBody" data-i18n-skip="1"></div>
      </dialog>
    </section>`;

    attachLightDismissFallback($('skillActionDialog'));

    const searchInput = $('hubSkillSearch');
    if (searchInput) {
      searchInput.oninput = ev => {
        hubSearch = ev.target.value || '';
        applyLocalFilterAndRender(activeSkillUid);
      };
    }
    const newBtn = $('mySkillNewBtn');
    if (newBtn) newBtn.onclick = () => openCreateSkillDialog();
    const impDirBtn = $('mySkillImportDirBtn');
    if (impDirBtn) impDirBtn.onclick = () => $('mySkillImportDir')?.click();
    const impDirInput = $('mySkillImportDir');
    if (impDirInput) impDirInput.onchange = e => importFolder(e.target.files);
  }

  /* ===================== Global Save Shortcut & Language Listener ===================== */
  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    if (!window.__rooftopSkillsKeydownBound) {
      window.__rooftopSkillsKeydownBound = true;
      window.addEventListener('keydown', ev => {
        if (detailViewMode !== 'editor' || !activeGraphBundle || !activeFileState?.editable) return;
        const root = $('skillsView');
        if (!root || !root.dataset?.mounted || root.hidden) return;
        if (root.classList?.contains && root.classList.contains('view') && !root.classList.contains('active')) return;
        const dlg = $('skillActionDialog');
        if (dlg && dlg.open) return;
        if (isSaveKeyEvent(ev)) {
          ev.preventDefault();
          void saveActiveNode();
        }
      });
    }
    if (!window.__rooftopSkillsLangBound) {
      window.__rooftopSkillsLangBound = true;
      window.addEventListener('rooftop:lang-changed', () => {
        if ($('skillsView')?.dataset?.mounted) {
          updateStaticLangTexts();
          applyLocalFilterAndRender(activeSkillUid);
        }
      });
    }
  }

  /* ===================== Instant In-Memory Filtering & Catalog Sync ===================== */
  function recomputeCounts(items) {
    const list = Array.isArray(items) ? items : [];
    return {
      all: list.length,
      user: list.filter(x => x.domain === 'user' || x.domain === 'private').length,
      official: list.filter(x => x.domain === 'official' || x.domain === 'service').length,
      strategy_skill: list.filter(x => x.category === 'strategy_skill').length,
      factor_skill: list.filter(x => x.category === 'factor_skill').length,
      data_analysis_skill: list.filter(x => x.category === 'data_analysis_skill').length,
      tool_skill: list.filter(x => x.category === 'tool_skill').length,
      general_skill: list.filter(x => x.category === 'general_skill').length,
    };
  }

  function normalizeCategoryFilter(cat) {
    if (cat === 'mine' || cat === 'private' || cat === 'local') return 'user';
    if (cat === 'service') return 'official';
    return cat || 'all';
  }

  function stripTrailingDomainToken(slugStr) {
    const parts = String(slugStr || '').split('-');
    const suffixes = new Set(['official', 'user', 'infra', 'service', 'private']);
    while (parts.length > 1 && suffixes.has(parts[parts.length - 1].toLowerCase())) {
      parts.pop();
    }
    return parts.join('-');
  }

  function filterItemsInMemory(items, cat, query) {
    const normCat = normalizeCategoryFilter(cat);
    const q = String(query || '').trim().toLowerCase();
    return (items || []).filter(it => {
      if (it.domain === 'infra') return false;
      if (normCat === 'user' && it.domain !== 'user' && it.domain !== 'private') return false;
      if (normCat === 'official' && it.domain !== 'official' && it.domain !== 'service') return false;
      if (!['all', 'user', 'official'].includes(normCat) && it.category !== normCat) return false;
      if (q) {
        const topicZh = normalizeSkillTopicList(it).join(' ');
        const topicDisp = resolveTopicDisplayLabel(it);
        const catMeta = CATEGORY_META[it.category] || CATEGORY_META.general_skill;
        const srcText = isLocalSkill(it) ? '本地 local' : '官方推荐 official';
        const hay = `${it.title || ''} ${it.base_slug || ''} ${it.description || ''} ${catMeta.zh} ${catMeta.en} ${srcText} ${topicZh} ${topicDisp} ${it.tag_en || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function resolveMatchingUid(items, selectUidOrId) {
    if (!selectUidOrId || !items.length) return null;
    const key = String(selectUidOrId);
    const noPrefix = key.replace(/^(official|user|infra|service|private|local|skill|strategy|factor|data|tool|general):/, '');
    const stripped = stripTrailingDomainToken(noPrefix.replace(/_/g, '-')).toLowerCase();

    const exact = items.find(it => it.uid === key || it.id === key || it.dir_name === key || it.name === key);
    if (exact) return exact.uid;

    const byBase = items.find(it =>
      String(it.base_slug || '').replace(/_/g, '-').toLowerCase() === stripped
      || String(it.id || '').replace(/^skill::/, '').replace(/_/g, '-').toLowerCase() === stripped
    );
    return byBase ? byBase.uid : null;
  }

  function renderCategoryBar() {
    const bar = $('skillCatBar');
    if (!bar) return;
    const en = isEn();
    const c = skState.counts || {};
    const normActive = normalizeCategoryFilter(activeCategory);
    const defs = [
      ['all', en ? 'All' : '全部', c.all ?? skState.allItems.length],
      ['user', en ? 'local' : '本地', c.user ?? c.private ?? 0],
      ['official', en ? 'official' : '官方推荐', c.official ?? c.service ?? 0],
      ['strategy_skill', en ? 'strategy' : '策略', c.strategy_skill ?? 0],
      ['factor_skill', en ? 'factor' : '因子', c.factor_skill ?? 0],
      ['data_analysis_skill', en ? 'data analysis' : '数据分析', c.data_analysis_skill ?? 0],
      ['tool_skill', en ? 'tool' : '工具类', c.tool_skill ?? 0],
    ];
    if (Number(c.general_skill || 0) > 0 || normActive === 'general_skill') {
      defs.push(['general_skill', en ? 'general' : '通用', c.general_skill ?? 0]);
    }
    bar.setAttribute('data-i18n-skip', '1');
    bar.innerHTML = defs.map(([k, lbl, cnt]) =>
      `<button type="button" class="skill-cat-pill${normActive === k ? ' is-active' : ''}" data-i18n-skip="1" data-skill-cat="${esc(k)}" aria-pressed="${normActive === k}">${esc(lbl)} <b>${Number(cnt || 0)}</b></button>`
    ).join('');
    bar.querySelectorAll('[data-skill-cat]').forEach(btn => {
      btn.onclick = () => {
        activeCategory = btn.dataset.skillCat || 'all';
        applyLocalFilterAndRender(null);
      };
    });
  }

  function renderHubList() {
    const box = $('mySkillResults');
    if (!box) return;
    const en = isEn();
    box.innerHTML = skState.filteredItems.map(s => {
      const sel = s.uid === activeSkillUid;
      const isHetero = s.paradigm === 'heterogeneous_skill' || Number(s.node_count || 0) > 1;
      const rawDescText = s.description || s.base_slug || '';
      const dispTitle = trSkillText(s.title);
      const dispDesc = trSkillText(rawDescText);
      return `<button type="button" class="remote-skill-card${sel ? ' is-active' : ''}" data-hub-uid="${esc(s.uid)}" aria-current="${sel ? 'true' : 'false'}">
        <strong>${esc(dispTitle)}</strong>
        <div class="sk-card-badges" data-i18n-skip="1">${domainBadge(s)}${categoryBadge(s)}${structureBadge(isHetero)}${topicBadge(s)}</div>
        ${dispDesc ? `<small>${esc(dispDesc)}</small>` : ''}
      </button>`;
    }).join('') || `<p class="empty-state">${esc(en ? 'No matching Skills. Switch filters or click "+ New Skill".' : '当前筛选条件下暂无 Skill，可切换筛选或点击右上角「＋ 新建 Skill」。')}</p>`;

    box.querySelectorAll('[data-hub-uid]').forEach(b => {
      b.onclick = () => void openSkillGraph(b.dataset.hubUid);
    });
  }

  function formatCountStatus(n) {
    return isEn() ? `${n} ${n === 1 ? 'item' : 'items'}` : `共 ${n} 项`;
  }

  function applyLocalFilterAndRender(selectUidOrId = null) {
    const root = $('skillsView');
    if (!root || !root.dataset.mounted) return;
    updateStaticLangTexts();
    skState.filteredItems = filterItemsInMemory(skState.allItems, activeCategory, hubSearch);
    renderCategoryBar();
    const stateEl = $('mySkillState');
    if (stateEl) stateEl.textContent = formatCountStatus(skState.filteredItems.length);

    let targetUid = resolveMatchingUid(skState.filteredItems, selectUidOrId);
    if (!targetUid && activeSkillUid && skState.filteredItems.some(it => it.uid === activeSkillUid)) {
      targetUid = activeSkillUid;
    }
    if (!targetUid && skState.filteredItems.length) {
      targetUid = skState.filteredItems[0].uid;
    }

    renderHubList();
    if (targetUid) {
      if (targetUid === activeSkillUid && activeGraphBundle && activeGraphBundle.skill?.uid === targetUid) {
        renderHubWorkspace();
        return Promise.resolve();
      }
      return openSkillGraph(targetUid);
    }
    detailViewMode = 'graph';
    syncEditingLayoutClass();
    const detail = $('mySkillDetail');
    if (detail) detail.innerHTML = `<p class="empty-state">${esc(isEn() ? 'No Skills in this category.' : '当前分类下暂无 Skill。')}</p>`;
    return Promise.resolve();
  }

  async function fetchCatalogData({ force = false, silent = false, selectUidOrId = null } = {}) {
    if (!force && skState.inflightPromise) {
      if (!silent && !skState.allItems.length) {
        const waitToken = window.RoofTopUiLoading?.begin?.({
          view: 'skills',
          key: 'skills-catalog',
          label: isEn() ? 'Loading Skills catalog & topology…' : '正在加载 Skills 目录与异构拓扑…',
          maxMs: 24000,
        }) || 0;
        try {
          return await skState.inflightPromise;
        } finally {
          window.RoofTopUiLoading?.end?.(waitToken);
        }
      }
      return skState.inflightPromise;
    }
    if (!silent) skState.loading = true;
    const loadToken = !silent ? (window.RoofTopUiLoading?.begin?.({
      view: 'skills',
      key: 'skills-catalog',
      label: isEn() ? 'Loading Skills catalog & topology…' : '正在加载 Skills 目录与异构拓扑…',
      maxMs: 24000,
    }) || 0) : 0;

    const p = (async () => {
      try {
        const params = new URLSearchParams({ include_initial: '1' });
        if (force) params.set('force', '1');
        if (selectUidOrId || activeSkillUid) params.set('selected_uid', String(selectUidOrId || activeSkillUid));
        const payload = await getJson(`/api/skills/catalog?${params.toString()}`);

        skState.allItems = payload.items || [];
        skState.counts = payload.counts || recomputeCounts(skState.allItems);
        skState.domains = payload.domains || skState.domains;
        skState.error = null;
        skState.lastLoadedAt = Date.now();

        if (payload.initial_bundle?.skill?.uid) {
          skState.graphCache.set(payload.initial_bundle.skill.uid, payload.initial_bundle);
        }

        if (!force && payload?.cache?.refreshing) {
          window.setTimeout(() => {
            if (!document.hidden && !editorDirty) {
              void fetchCatalogData({ force: false, silent: true });
            }
          }, 3800);
        }
        return payload;
      } catch (err) {
        if (!skState.allItems.length) {
          skState.error = err.message || (isEn() ? 'Failed to load Skills catalog' : '加载 Skills 目录失败');
        }
        return null;
      } finally {
        skState.inflightPromise = null;
        if (!silent) skState.loading = false;
        window.RoofTopUiLoading?.end?.(loadToken);
        const root = $('skillsView');
        if (root && root.dataset.mounted && (!editorDirty || !activeGraphBundle)) {
          applyLocalFilterAndRender(selectUidOrId);
        }
      }
    })();

    skState.inflightPromise = p;
    return p;
  }

  function setLoadedFileState(fileObj) {
    activeFileState = fileObj ? { ...fileObj } : null;
    activeFileBaselineContent = activeFileState ? String(activeFileState.content ?? '') : '';
  }

  function applyLoadedBundle(bundle, preserveNodePath = null, statusMsg = '') {
    activeGraphBundle = bundle;
    activeSkillUid = bundle.skill.uid;
    skState.graphCache.set(bundle.skill.uid, bundle);
    const nodes = bundle.graph?.nodes || [];
    const wanted = preserveNodePath && nodes.some(n => n.path === preserveNodePath)
      ? preserveNodePath
      : (bundle.default_file?.path || nodes[0]?.path || null);
    selectedNodePath = wanted;
    if (wanted && bundle.default_file && bundle.default_file.path === wanted) {
      setLoadedFileState(bundle.default_file);
    } else {
      setLoadedFileState(null);
    }
    renderHubList();
    renderHubWorkspace(statusMsg);
  }

  async function openSkillGraph(uid, preserveNodePath = null, statusMsg = '') {
    if (uid !== activeSkillUid && editorDirty && !confirm(isEn() ? 'Discard unsaved changes and switch Skill?' : '当前节点有未保存的编辑内容，确定切换 Skill 吗？')) return;
    editorDirty = false;
    previewMode = false;
    detailViewMode = 'graph';
    activeSkillUid = uid;
    syncEditingLayoutClass();
    renderHubList();

    const cached = skState.graphCache.get(uid);
    if (cached) {
      applyLoadedBundle(cached, preserveNodePath, statusMsg);
      if (selectedNodePath && !activeFileState) {
        try {
          const loaded = await getJson(`/api/skills/node-file?uid=${encodeURIComponent(uid)}&path=${encodeURIComponent(selectedNodePath)}`);
          setLoadedFileState(loaded);
          renderNodeInspector(statusMsg);
        } catch (_) {}
      }
      return;
    }

    const box = $('mySkillDetail');
    if (box && !box.children?.length) {
      box.innerHTML = `<p class="empty-state">${esc(isEn() ? 'Loading Skill graph…' : '正在读取 Skill 图结构…')}</p>`;
    }
    const graphToken = window.RoofTopUiLoading?.begin?.({
      view: 'skills',
      key: 'skills-graph',
      label: isEn() ? 'Loading Skill topology…' : '正在读取 Skill 异构拓扑…',
      maxMs: 20000,
    }) || 0;
    try {
      const bundle = await getJson(`/api/skills/graph?uid=${encodeURIComponent(uid)}`);
      applyLoadedBundle(bundle, preserveNodePath, statusMsg);
      if (selectedNodePath && !activeFileState) {
        const loaded = await getJson(`/api/skills/node-file?uid=${encodeURIComponent(uid)}&path=${encodeURIComponent(selectedNodePath)}`);
        setLoadedFileState(loaded);
        renderNodeInspector(statusMsg);
      }
    } catch (err) {
      if (box) box.innerHTML = `<p class="empty-state">${esc((isEn() ? 'Load failed: ' : '读取失败：') + err.message)}</p>`;
    } finally {
      window.RoofTopUiLoading?.end?.(graphToken);
    }
  }

  async function selectHubNode(relPath, options = {}) {
    if (!activeGraphBundle || !relPath) return;
    const isSameNode = relPath === selectedNodePath && activeFileState && activeFileState.path === relPath;
    if (!isSameNode && editorDirty && !confirm(isEn() ? 'Discard unsaved changes and switch node?' : '当前节点有未保存的修改，确定切换到其他节点吗？')) return;

    const nodeMeta = (activeGraphBundle.graph?.nodes || []).find(n => n.path === relPath);
    if (!isSameNode) {
      editorDirty = false;
      previewMode = false;
      selectedNodePath = relPath;
      try {
        const loaded = await getJson(`/api/skills/node-file?uid=${encodeURIComponent(activeGraphBundle.skill.uid)}&path=${encodeURIComponent(relPath)}`);
        setLoadedFileState(loaded);
      } catch (err) {
        detailViewMode = 'graph';
        renderHubWorkspace();
        const inspector = $('skillNodeInspector');
        if (inspector) inspector.innerHTML = `<div class="skill-node-inspector"><p class="empty-state">${esc((isEn() ? 'Failed to read node: ' : '节点读取失败：') + err.message)}</p></div>`;
        return;
      }
    }

    const canEdit = Boolean(activeFileState?.editable ?? nodeMeta?.editable);
    if (canEdit && options.stayInGraph !== true) {
      detailViewMode = 'editor';
      previewMode = false;
      renderHubWorkspace();
      requestAnimationFrame(() => {
        const ta = $('skNodeEditorTextarea');
        if (ta) {
          ta.focus?.();
          ta.setSelectionRange?.(0, 0);
        }
      });
    } else {
      detailViewMode = 'graph';
      renderHubWorkspace();
      requestAnimationFrame(() => {
        $('skillNodeInspector')?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
      });
    }
  }

  function renderGraphOnly() {
    const graphHost = $('skillGraphHost');
    if (!graphHost || !activeGraphBundle) return;
    renderSkillGraphCard(graphHost, activeGraphBundle.graph, selectedNodePath, path => void selectHubNode(path));
  }

  function renderDedicatedEditorView(box, statusMsg = '') {
    const en = isEn();
    const s = activeGraphBundle.skill;
    const f = activeFileState;
    if (!f || !f.editable) {
      detailViewMode = 'graph';
      renderHubWorkspace(statusMsg);
      return;
    }
    syncEditingLayoutClass();

    const isMd = f.ext === '.md';
    const isOfficial = !isLocalSkill(s);
    const saveDisabled = isOfficial && !editorDirty;
    const editableNodes = (activeGraphBundle.graph?.nodes || []).filter(n => n.editable);
    const switcherHtml = editableNodes.length > 1
      ? `<div class="skill-editor-node-tabs" role="tablist" aria-label="${esc(en ? 'Switch editable nodes' : '切换可编辑节点')}">${editableNodes.map(n =>
          `<button type="button" role="tab" aria-selected="${n.path === f.path}" class="skill-node-chip${n.path === f.path ? ' is-active' : ''}" data-sk-edit-switch="${esc(n.path)}" title="${esc(n.path)}">✏️ ${formatFilenameHtml(n.label)}</button>`
        ).join('')}</div>`
      : '';

    const editableBadgeText = en ? `editable (${f.ext})` : `可编辑 (${f.ext})`;

    box.innerHTML = `<div class="skill-editor-shell skill-node-editor-page" id="skillNodeInspector" data-wf-tour="skill-node-editor" data-i18n-skip="1">
      <div class="skill-editor-page-bar">
        <div class="skill-editor-page-left">
          <button type="button" id="skEditorBackBtn" class="secondary-button">${esc(en ? '← Back to Graph' : '← 返回图结构')}</button>
          <div class="skill-editor-crumb">
            ${domainBadge(s)}
            <span class="skill-editor-crumb-skill">${esc(trSkillText(s.title))}</span>
            <span class="skill-editor-crumb-sep">/</span>
            <strong class="skill-editor-crumb-file">${esc(f.path)}</strong>
            ${badge(editableBadgeText, 'editable')}
            <small>${esc(formatSize(f.size))}</small>
          </div>
        </div>
        <div class="skill-editor-page-actions">
          <output id="skNodeStatus" class="skill-edit-status" role="status">${esc(statusMsg)}</output>
          ${isMd ? `<button type="button" class="secondary-button" id="skNodeTogglePreview">${esc(previewMode ? (en ? 'Edit Source' : '返回编辑') : (en ? 'Preview' : 'Markdown 预览'))}</button>` : ''}
          <button type="button" id="skNodeSaveBtn" class="primary-button"${saveDisabled ? ' disabled' : ''}>${esc(saveButtonLabel())}</button>
        </div>
      </div>

      ${switcherHtml}

      <div class="skill-editor-page-body">
        ${previewMode && isMd
          ? `<div class="skill-md-preview is-fullpage"><p>${simpleMdToHtml(f.content)}</p></div>`
          : `<textarea id="skNodeEditorTextarea" class="skill-node-textarea is-fullpage" spellcheck="false" aria-label="${esc((en ? 'Edit node ' : '编辑节点 ') + f.path)}">${esc(f.content || '')}</textarea>`}
      </div>
    </div>`;

    const backBtn = $('skEditorBackBtn');
    if (backBtn) {
      backBtn.onclick = () => {
        if (editorDirty && !confirm(isEn() ? 'Discard unsaved changes and return to Graph?' : '当前节点有未保存的修改，确定返回图结构吗？')) return;
        if (editorDirty && activeFileState) {
          activeFileState.content = activeFileBaselineContent;
        }
        editorDirty = false;
        previewMode = false;
        detailViewMode = 'graph';
        renderHubWorkspace();
      };
    }

    box.querySelectorAll('[data-sk-edit-switch]').forEach(btn => {
      btn.onclick = () => void selectHubNode(btn.dataset.skEditSwitch);
    });

    const ta = $('skNodeEditorTextarea');
    if (ta) {
      ta.oninput = () => {
        activeFileState.content = ta.value;
        editorDirty = (ta.value !== activeFileBaselineContent);
        const saveBtn = $('skNodeSaveBtn');
        if (saveBtn) saveBtn.disabled = Boolean(isOfficial && !editorDirty);
        const st = $('skNodeStatus');
        if (st) st.textContent = editorDirty ? (isEn() ? '● Unsaved changes' : '● 有未保存修改') : '';
      };
      ta.onkeydown = ev => {
        if (isSaveKeyEvent(ev)) {
          ev.preventDefault();
          ev.stopPropagation?.();
          return saveActiveNode();
        }
        return undefined;
      };
    }

    const prevBtn = $('skNodeTogglePreview');
    if (prevBtn) {
      prevBtn.onclick = () => {
        previewMode = !previewMode;
        renderDedicatedEditorView(box, $('skNodeStatus')?.textContent || '');
      };
    }
    const saveBtn = $('skNodeSaveBtn');
    if (saveBtn) saveBtn.onclick = () => void saveActiveNode();
  }

  function renderHubWorkspace(statusMsg = '') {
    const box = $('mySkillDetail');
    if (!box || !activeGraphBundle) return;

    if (detailViewMode === 'editor' && activeFileState?.editable) {
      renderDedicatedEditorView(box, statusMsg);
      return;
    }
    detailViewMode = 'graph';
    syncEditingLayoutClass();

    const en = isEn();
    const s = activeGraphBundle.skill;
    const g = activeGraphBundle.graph;
    const isHetero = Boolean(g.is_heterogeneous);
    const isUser = isLocalSkill(s);

    const abSum = (s.ablation_summary && typeof s.ablation_summary === 'object') ? s.ablation_summary : null;
    const isMaxTuned = s.tuning_status === 'max_return_tuned' || Boolean(abSum);
    const tunedRetVal = Number(abSum?.tuned_metrics?.period_full?.total_return_pct);
    const topSensList = (Array.isArray(abSum?.top_sensitive_params) ? abSum.top_sensitive_params : []).slice(0, 3).map(x => String(x?.parameter || '').trim()).filter(Boolean);
    const epObj = (s.execution_policy && typeof s.execution_policy === 'object') ? s.execution_policy : {};
    const recObj = (s.recommended_params && typeof s.recommended_params === 'object') ? s.recommended_params : {};
    const timingVal = String(recObj.execution_timing || epObj.execution_timing || '');
    const tunedMetaStrip = isMaxTuned
      ? `<div class="qbt-tuning-strip" style="margin:6px 0 2px">
          <span class="qbt-tuning-pill is-tuned">✨ ${esc(en ? 'Auto-Tuned Max Return' : '已自动消融调优 · 最高收益版')}${Number.isFinite(tunedRetVal) ? ` (${tunedRetVal >= 0 ? '+' : ''}${tunedRetVal.toFixed(1)}%)` : ''}</span>
          ${topSensList.length ? `<span class="qbt-tuning-pill is-sens">${esc(en ? 'Top sensitive: ' : 'Top敏感: ')}${esc(topSensList.join(' / '))}</span>` : ''}
          ${timingVal === 'pre_close' ? `<span class="qbt-tuning-pill is-timing">🕒 ${esc(en ? 'Pre-close 14:45' : '停盘前15分钟 14:45 调仓')}</span>` : ''}
        </div>`
      : '';

    box.innerHTML = `<div class="skill-editor-shell" data-i18n-skip="1">
      <div class="skill-editor-head">
        <div>
          <div class="skill-head-badges" data-i18n-skip="1">
            ${domainBadge(s)}
            ${categoryBadge(s)}
            ${structureBadge(isHetero)}
            ${topicBadge(s)}
          </div>
          <h3>${esc(trSkillText(s.title))}</h3>
          ${tunedMetaStrip}
          ${s.description ? `<p class="skill-head-desc">${esc(trSkillText(s.description))}</p>` : ''}
        </div>
        <div class="skill-head-actions">
          ${s.backtest_route ? `<button type="button" id="hubGoBacktestBtn" class="primary-button">${esc(translateBacktestBtnLabel(s))}</button>` : ''}
          ${isUser && s.category !== 'tool_skill' ? `<button type="button" id="hubOneClickBtBtn" class="secondary-button">${esc(en ? 'Quick Backtest' : '一键回测')}</button>` : ''}
          ${isUser ? `<button type="button" id="hubEditTagsBtn" class="secondary-button">${esc(en ? 'Edit Tags' : '编辑标签')}</button>` : ''}
          ${isUser && s.writable ? `<button type="button" id="hubAddNodeBtn" class="secondary-button">${esc(en ? '+ Add .md/.txt Node' : '＋ 新增 .md/.txt 节点')}</button>` : ''}
          ${isUser && s.deletable ? `<button type="button" id="hubDeleteSkillBtn" class="secondary-button">${esc(en ? 'Delete' : '删除')}</button>` : ''}
        </div>
      </div>

      <div id="skillGraphHost"></div>
      <div id="skillNodeInspector" data-wf-tour="skill-node-editor"></div>
      <div id="mySkillBtResult" class="skill-bt-result"></div>
    </div>`;

    renderGraphOnly();
    renderNodeInspector(statusMsg);

    const goBt = $('hubGoBacktestBtn');
    if (goBt) {
      goBt.onclick = async () => {
        if (s.backtest_route === 'strategy') {
          const cleanId = String(s.backtest_id || s.id).replace(/^skill::/, '');
          await window.BacktestWorkflow?.openConstructedArtifact?.({ artifact_type: 'factor_skill', target_route: 'strategy', skill_id: cleanId });
        } else if (s.backtest_route === 'models') {
          await window.BacktestWorkflow?.openConstructedArtifact?.({ artifact_type: 'strategy_skill', target_route: 'models', strategy_id: s.backtest_id || s.id });
        } else if (s.backtest_route === 'dataskillbt') {
          await window.BacktestWorkflow?.openConstructedArtifact?.({ artifact_type: 'data_analysis_skill', target_route: 'dataskillbt', skill_id: s.backtest_id || s.id });
        } else {
          window.navigateWorkspace?.(s.backtest_route);
        }
      };
    }

    const oneClickBtn = $('hubOneClickBtBtn');
    if (oneClickBtn) oneClickBtn.onclick = () => void runOneClickBacktest(s);

    const editTagsBtn = $('hubEditTagsBtn');
    if (editTagsBtn) editTagsBtn.onclick = () => openEditTagsDialog(s);

    const addNodeBtn = $('hubAddNodeBtn');
    if (addNodeBtn) addNodeBtn.onclick = () => openAddNodeDialog(s);

    const delBtn = $('hubDeleteSkillBtn');
    if (delBtn) {
      delBtn.onclick = async () => {
        const msg = isEn()
          ? `Delete local Skill "${s.title}"? This action cannot be undone.`
          : `确定删除本地 Skill「${s.title}」吗？此操作不可撤销。`;
        if (!confirm(msg)) return;
        try {
          await postJson('/api/my-skills/delete', { name: s.name });
          skState.graphCache.delete(s.uid);
          activeSkillUid = null;
          activeGraphBundle = null;
          editorDirty = false;
          detailViewMode = 'graph';
          await refreshCatalogInMemory(null);
          applyLocalFilterAndRender(null);
        } catch (err) {
          alert((isEn() ? 'Delete failed: ' : '删除失败：') + err.message);
        }
      };
    }
  }

  function renderNodeInspector(statusMsg = '') {
    const inspector = $('skillNodeInspector');
    if (!inspector) return;
    const en = isEn();
    if (!activeFileState) {
      inspector.innerHTML = `<div class="skill-node-inspector"><p class="empty-state">${esc(en ? 'Click any .md / .txt node above to open the editor; other file types are read-only.' : '点击上方任意 .md / .txt 节点即可直接进入编辑页面；其他文件类型仅支持只读查看。')}</p></div>`;
      return;
    }

    const f = activeFileState;
    if (f.editable) {
      inspector.innerHTML = `<div class="skill-node-inspector is-jump-banner">
        <div class="skill-node-inspector-head" style="margin-bottom:0">
          <div class="skill-node-path-crumb">
            <span>📄 ${esc(f.path)}</span>
            ${badge(en ? `editable (${f.ext})` : `可编辑 (${f.ext})`, 'editable')}
            <small style="color:var(--muted);font-weight:400">${esc(formatSize(f.size))} · ${esc(en ? 'Click any .md / .txt node in the graph to edit' : '点击图中任意 .md / .txt 节点即可进入全屏编辑')}</small>
          </div>
          <div style="display:flex;gap:8px;align-items:center">
            ${statusMsg ? `<output class="skill-edit-status" role="status">${esc(statusMsg)}</output>` : ''}
            <button type="button" id="skOpenEditorPageBtn" class="primary-button">${esc(en ? '✏️ Open Editor' : '✏️ 进入编辑页面')}</button>
          </div>
        </div>
      </div>`;
      const openBtn = $('skOpenEditorPageBtn');
      if (openBtn) {
        openBtn.onclick = () => void selectHubNode(f.path);
      }
    } else {
      inspector.innerHTML = `<div class="skill-node-inspector">
        <div class="skill-node-inspector-head">
          <div class="skill-node-path-crumb">
            <span>🔒 ${esc(f.path)}</span>
            ${badge(en ? `read-only (${f.ext || 'binary'})` : `只读 (${f.ext || '非文本'})`, 'readonly')}
            <small style="color:var(--muted);font-weight:400">${esc(formatSize(f.size))}</small>
          </div>
        </div>
        <div class="skill-readonly-notice">
          <span>🔒</span>
          <span>${esc(en ? 'Only .md and .txt files are editable; this node is read-only.' : (f.readonly_reason || '仅支持编辑 .md 和 .txt 文件；当前文件类型仅提供只读查看。'))}</span>
        </div>
        <pre class="skill-readonly-body">${esc(f.content || '')}</pre>
      </div>`;
    }
  }

  async function refreshCatalogInMemory(preferredUid = null) {
    const catData = await getJson('/api/skills/catalog');
    skState.allItems = catData.items || [];
    skState.counts = catData.counts || recomputeCounts(skState.allItems);
    skState.domains = catData.domains || skState.domains;
    skState.lastLoadedAt = Date.now();
    if (preferredUid && (activeCategory === 'official' || activeCategory === 'service') && String(preferredUid).startsWith('user:')) {
      activeCategory = 'all';
    }
    skState.filteredItems = filterItemsInMemory(skState.allItems, activeCategory, hubSearch);
    renderCategoryBar();
    renderHubList();
    const stateEl = $('mySkillState');
    if (stateEl) stateEl.textContent = formatCountStatus(skState.filteredItems.length);
  }

  async function saveActiveNode(overrideContent = null) {
    if (!activeGraphBundle || !activeFileState || !activeFileState.editable) return false;
    if (!editorDirty && overrideContent === null) {
      return false;
    }
    const en = isEn();
    const content = overrideContent !== null ? overrideContent : ($('skNodeEditorTextarea')?.value ?? activeFileState.content ?? '');
    const saveBtn = $('skNodeSaveBtn');
    const st = $('skNodeStatus');
    if (saveBtn) saveBtn.disabled = true;
    if (st) st.textContent = en ? 'Saving…' : '正在保存…';
    try {
      const res = await postJson('/api/skills/node-file/save', {
        uid: activeGraphBundle.skill.uid,
        path: activeFileState.path,
        content,
      });
      if (res.noop_unmodified) {
        editorDirty = false;
        if (st) st.textContent = '';
        return false;
      }
      const newBundle = { skill: res.skill, graph: res.graph, default_file: res.default_file };
      activeSkillUid = res.skill.uid;
      activeGraphBundle = newBundle;
      skState.graphCache.set(res.skill.uid, newBundle);
      setLoadedFileState(res.saved_file || { ...activeFileState, content });
      editorDirty = false;
      await refreshCatalogInMemory(res.skill.uid);
      const toastMsg = (res.forked_to_user || res.forked_to_private)
        ? (en ? '✓ Saved as local Skill' : '✓ 已保存为本地 Skill')
        : (en ? `✓ Saved ${activeFileState.path}` : `✓ 已保存 ${activeFileState.path}`);
      renderHubWorkspace(toastMsg);
      return true;
    } catch (err) {
      if (st) st.textContent = (en ? 'Save failed: ' : '保存失败：') + err.message;
      if (saveBtn) saveBtn.disabled = false;
      return false;
    }
  }

  /* ===================== Native Dialog Flows (Create Skill / Edit Tags / Add Node) ===================== */
  function buildTopicChipsHtml(activeZh = '') {
    const en = isEn();
    const noneChip = `<button type="button" class="skill-topic-preset-chip${!activeZh ? ' is-active' : ''}" data-topic-zh="" data-topic-en="">${esc(en ? 'None' : '无主题标签')}</button>`;
    const chips = TOPIC_PRESETS.slice(0, 12).map(p => {
      const isAct = activeZh === p.zh;
      return `<button type="button" class="skill-topic-preset-chip${isAct ? ' is-active' : ''}" data-topic-zh="${esc(p.zh)}" data-topic-en="${esc(p.en)}">${esc(en ? p.en : p.zh)}</button>`;
    }).join('');
    return `<div class="skill-topic-preset-bar" role="group" aria-label="${esc(en ? 'Topic tag presets' : '预设主题标签')}">${noneChip}${chips}</div>`;
  }

  function validateClientTopicInputs(topicZh, topicEn, allowSkillWord = false) {
    const en = isEn();
    const tZh = String(topicZh || '').trim();
    const tEn = String(topicEn || '').trim();
    if (/[,，;；\n]/.test(tZh) || /[,，;；\n]/.test(tEn)) {
      return en ? 'At most 1 topic tag is allowed.' : '主题标签最多仅允许设置 1 个';
    }
    if (!allowSkillWord && (/skill/i.test(tZh) || /skill/i.test(tEn))) {
      return en ? 'Tag names must not contain the word "Skill".' : '标签名称中不能包含“Skill”字样';
    }
    if (tZh && isBannedTopicTag(tZh, allowSkillWord ? { category: 'skill_creator' } : null)) {
      return en ? 'Topic tag must not duplicate Source, Category, or Structure tags.' : '主题标签不能与来源、类别或结构标签重复';
    }
    if (tEn && isBannedTopicTag(tEn, allowSkillWord ? { category: 'skill_creator' } : null)) {
      return en ? 'English topic tag must not duplicate Source, Category, or Structure tags.' : '英文主题标签不能与来源、类别或结构标签重复';
    }
    if (tEn && CJK_RE.test(tEn)) {
      return en ? 'English topic tag must use English letters only.' : '英文主题标签请使用英文字符';
    }
    return '';
  }

  function openCreateSkillDialog() {
    const dlg = $('skillActionDialog');
    const body = $('skillDialogBody');
    if (!dlg || !body) return;
    const en = isEn();
    dlg.classList.remove('is-wide');
    body.innerHTML = `<div class="skill-modal-head">
        <h1 id="skillDialogTitle">${esc(en ? 'New Skill' : '新建 Skill')}</h1>
        <button type="button" class="secondary-button" data-dlg-close aria-label="${esc(en ? 'Close' : '关闭')}">×</button>
      </div>
      <form id="mySkillCreateForm" class="skill-editor-form">
        <div class="skill-modal-grid">
          <label><span>${esc(en ? 'Name *' : '名称 *')}</span><input id="newSkillTitle" required placeholder="${esc(en ? 'e.g. Dividend Low-Vol Rotation' : '例如：红利低波 ETF 轮动')}"></label>
          <label><span>${esc(en ? 'Category' : '类别')}</span>
            <select id="newSkillCategory">
              <option value="strategy_skill">${esc(en ? 'strategy' : '策略')}</option>
              <option value="factor_skill">${esc(en ? 'factor' : '因子')}</option>
              <option value="data_analysis_skill">${esc(en ? 'data analysis' : '数据分析')}</option>
              <option value="tool_skill">${esc(en ? 'tool' : '工具类')}</option>
              <option value="general_skill">${esc(en ? 'general' : '通用')}</option>
            </select>
          </label>
        </div>
        <div class="skill-modal-grid">
          <label><span>${esc(en ? 'Topic Tag (optional, max 1)' : '主题标签（可选，最多 1 个）')}</span><input id="newSkillTopic" maxlength="24" placeholder="${esc(en ? 'e.g. 红利低波' : '例如：红利低波')}"></label>
          <label><span>${esc(en ? 'English Topic Tag (optional)' : '英文主题标签（可选）')}</span><input id="newSkillTopicEn" maxlength="32" placeholder="${esc(en ? 'e.g. dividend low-vol' : '例如：dividend low-vol')}"></label>
        </div>
        ${buildTopicChipsHtml('')}
        <label><span>${esc(en ? 'Description' : '简介')}</span><input id="newSkillDesc" placeholder="${esc(en ? 'One-line summary of scope and rules' : '一句话说明适用场景与核心逻辑')}"></label>
        <label><span>${esc(en ? 'SKILL.md Content' : 'SKILL.md 正文')}</span>
          <textarea id="newSkillContent" rows="10" placeholder="${esc(en ? '# Scope\n\n# Core Rules\n\n# Risk Controls' : '# 适用场景\n\n# 核心规则\n\n# 风控与退出条件')}"></textarea>
        </label>
        <div class="skill-modal-foot">
          <output id="newSkillStatus" class="skill-edit-status" role="status" style="margin-right:auto"></output>
          <button type="button" class="secondary-button" data-dlg-close>${esc(en ? 'Cancel' : '取消')}</button>
          <button type="submit" class="primary-button">${esc(en ? 'Create' : '创建')}</button>
        </div>
      </form>`;

    body.querySelectorAll('[data-dlg-close]').forEach(b => { b.onclick = () => dlg.close('cancel'); });
    body.querySelectorAll('[data-topic-zh]').forEach(chip => {
      chip.onclick = () => {
        body.querySelectorAll('[data-topic-zh]').forEach(c => c.classList.remove('is-active'));
        chip.classList.add('is-active');
        const zhInput = $('newSkillTopic');
        const enInput = $('newSkillTopicEn');
        if (zhInput) zhInput.value = chip.dataset.topicZh || '';
        if (enInput) enInput.value = chip.dataset.topicEn || '';
      };
    });

    const form = $('mySkillCreateForm');
    if (form) {
      form.onsubmit = async ev => {
        ev.preventDefault();
        const st = $('newSkillStatus');
        const topicZh = $('newSkillTopic')?.value.trim() || '';
        const topicEn = $('newSkillTopicEn')?.value.trim() || '';
        const errMsg = validateClientTopicInputs(topicZh, topicEn, false);
        if (errMsg) {
          if (st) st.textContent = errMsg;
          return;
        }
        if (st) st.textContent = en ? 'Creating…' : '正在创建…';
        try {
          const s = await postJson('/api/my-skills/create', {
            title: $('newSkillTitle').value.trim(),
            category: $('newSkillCategory').value,
            topic_tag: topicZh,
            topic_tag_en: topicEn,
            description: $('newSkillDesc').value.trim(),
            content: $('newSkillContent').value,
          });
          dlg.close('created');
          if (activeCategory === 'official' || activeCategory === 'service') activeCategory = 'all';
          const targetUid = `user:${s.name}`;
          await refreshCatalogInMemory(targetUid);
          applyLocalFilterAndRender(targetUid);
        } catch (err) {
          if (st) st.textContent = (en ? 'Create failed: ' : '创建失败：') + err.message;
        }
      };
    }
    dlg.showModal?.();
  }

  function openEditTagsDialog(skill) {
    const dlg = $('skillActionDialog');
    const body = $('skillDialogBody');
    if (!dlg || !body || !isLocalSkill(skill)) return;
    const en = isEn();
    const curTopics = normalizeSkillTopicList(skill);
    const curZh = curTopics[0] || '';
    const curEn = String(skill.tag_en || TOPIC_ZH_TO_EN[curZh] || '').trim();
    const curCat = CATEGORY_META[skill.category] ? skill.category : 'general_skill';
    const isHetero = skill.paradigm === 'heterogeneous_skill' || Number(skill.node_count || 0) > 1;

    dlg.classList.remove('is-wide');
    body.innerHTML = `<div class="skill-modal-head">
        <h1 id="skillDialogTitle">${esc(en ? `Edit Tags · ${skill.title}` : `编辑标签 · ${skill.title}`)}</h1>
        <button type="button" class="secondary-button" data-dlg-close aria-label="${esc(en ? 'Close' : '关闭')}">×</button>
      </div>
      <div class="skill-tag-legend-box">
        <div class="skill-tag-legend-title">${esc(en ? 'Tag Color Legend (max 1 tag per type)' : '标签颜色说明（每种颜色最多 1 个标签）')}</div>
        <div class="skill-tag-legend-row">
          <span>${badge(en ? 'local' : '本地', 'user')} <small>${esc(en ? 'Source (auto)' : '来源（自动）')}</small></span>
          <span>${badge(categoryLabelFor(curCat), 'origin')} <small>${esc(en ? 'Category (1)' : '类别（必选 1 个）')}</small></span>
          <span>${structureBadge(isHetero)} <small>${esc(en ? 'Structure (auto)' : '结构（自动）')}</small></span>
          <span>${badge(en ? 'topic' : '主题', 'tag')} <small>${esc(en ? 'Topic (0–1 optional)' : '主题（可选 0–1 个）')}</small></span>
        </div>
      </div>
      <form id="skEditTagsForm" class="skill-editor-form">
        <label><span>${esc(en ? 'Category' : '类别标签')}</span>
          <select id="editSkillCategory">
            <option value="strategy_skill"${curCat === 'strategy_skill' ? ' selected' : ''}>${esc(en ? 'strategy' : '策略')}</option>
            <option value="factor_skill"${curCat === 'factor_skill' ? ' selected' : ''}>${esc(en ? 'factor' : '因子')}</option>
            <option value="data_analysis_skill"${curCat === 'data_analysis_skill' ? ' selected' : ''}>${esc(en ? 'data analysis' : '数据分析')}</option>
            <option value="tool_skill"${curCat === 'tool_skill' ? ' selected' : ''}>${esc(en ? 'tool' : '工具类')}</option>
            <option value="general_skill"${curCat === 'general_skill' ? ' selected' : ''}>${esc(en ? 'general' : '通用')}</option>
          </select>
        </label>
        <div class="skill-modal-grid">
          <label><span>${esc(en ? 'Chinese Topic Tag (optional, max 1)' : '中文主题标签（可选，最多 1 个）')}</span>
            <input id="editSkillTopicZh" maxlength="24" value="${esc(curZh)}" placeholder="${esc(en ? 'Leave blank for none' : '留空表示不设主题标签')}">
          </label>
          <label><span>${esc(en ? 'English Topic Tag (optional)' : '英文主题标签（可选）')}</span>
            <input id="editSkillTopicEn" maxlength="32" value="${esc(curEn)}" placeholder="${esc(en ? 'e.g. momentum' : '例如：momentum')}">
          </label>
        </div>
        ${buildTopicChipsHtml(curZh)}
        <div class="skill-modal-foot">
          <output id="editTagsStatus" class="skill-edit-status" role="status" style="margin-right:auto"></output>
          <button type="button" id="clearTopicTagBtn" class="secondary-button">${esc(en ? 'Clear Topic' : '清空主题')}</button>
          <button type="button" class="secondary-button" data-dlg-close>${esc(en ? 'Cancel' : '取消')}</button>
          <button type="submit" class="primary-button">${esc(en ? 'Save Tags' : '保存标签')}</button>
        </div>
      </form>`;

    body.querySelectorAll('[data-dlg-close]').forEach(b => { b.onclick = () => dlg.close('cancel'); });
    body.querySelectorAll('[data-topic-zh]').forEach(chip => {
      chip.onclick = () => {
        body.querySelectorAll('[data-topic-zh]').forEach(c => c.classList.remove('is-active'));
        chip.classList.add('is-active');
        const zhIn = $('editSkillTopicZh');
        const enIn = $('editSkillTopicEn');
        if (zhIn) zhIn.value = chip.dataset.topicZh || '';
        if (enIn) enIn.value = chip.dataset.topicEn || '';
      };
    });
    const clearBtn = $('clearTopicTagBtn');
    if (clearBtn) {
      clearBtn.onclick = () => {
        const zhIn = $('editSkillTopicZh');
        const enIn = $('editSkillTopicEn');
        if (zhIn) zhIn.value = '';
        if (enIn) enIn.value = '';
        body.querySelectorAll('[data-topic-zh]').forEach(c => c.classList.toggle('is-active', !c.dataset.topicZh));
      };
    }

    const form = $('skEditTagsForm');
    if (form) {
      form.onsubmit = async ev => {
        ev.preventDefault();
        const st = $('editTagsStatus');
        const category = $('editSkillCategory')?.value || 'general_skill';
        const topicZh = $('editSkillTopicZh')?.value.trim() || '';
        const topicEn = $('editSkillTopicEn')?.value.trim() || '';
        const allowSkill = isSkillCreatorAllowed(skill);
        const errMsg = validateClientTopicInputs(topicZh, topicEn, allowSkill);
        if (errMsg) {
          if (st) st.textContent = errMsg;
          return;
        }
        if (st) st.textContent = en ? 'Saving…' : '正在保存…';
        try {
          const res = await postJson('/api/skills/tags', {
            uid: skill.uid,
            category,
            topic_tag: topicZh,
            topic_tag_en: topicEn,
          });
          const updatedBundle = { skill: res.skill, graph: res.graph, default_file: res.default_file };
          skState.graphCache.set(res.skill.uid, updatedBundle);
          dlg.close('saved');
          await refreshCatalogInMemory(res.skill.uid);
          applyLoadedBundle(updatedBundle, selectedNodePath, en ? '✓ Tags updated' : '✓ 标签已更新');
        } catch (err) {
          if (st) st.textContent = (en ? 'Save failed: ' : '保存失败：') + err.message;
        }
      };
    }
    dlg.showModal?.();
  }

  function openAddNodeDialog(skill) {
    const dlg = $('skillActionDialog');
    const body = $('skillDialogBody');
    if (!dlg || !body || !isLocalSkill(skill)) return;
    const en = isEn();
    dlg.classList.remove('is-wide');
    body.innerHTML = `<div class="skill-modal-head">
        <h1 id="skillDialogTitle">${esc(en ? `Add .md / .txt Node · ${skill.title}` : `为「${skill.title}」新增 .md / .txt 节点`)}</h1>
        <button type="button" class="secondary-button" data-dlg-close aria-label="${esc(en ? 'Close' : '关闭')}">×</button>
      </div>
      <form id="skAddNodeForm" class="skill-editor-form">
        <label><span>${esc(en ? 'Relative path (must end with .md or .txt)' : '相对路径（须以 .md 或 .txt 结尾）')}</span>
          <input id="skAddNodePath" required placeholder="${esc(en ? 'e.g. subskills/L1_risk_filter.md or notes/rules.txt' : '例如：subskills/L1_risk_filter.md 或 notes/rules.txt')}" value="subskills/L1_custom_module.md">
        </label>
        <label><span>${esc(en ? 'Node Content' : '节点内容')}</span>
          <textarea id="skAddNodeContent" rows="10" placeholder="${esc(en ? '# Submodule Rules\n\nWrite rules here…' : '# 子模块说明\n\n在此编写规则内容…')}"></textarea>
        </label>
        <div class="skill-modal-foot">
          <output id="skAddNodeStatus" class="skill-edit-status" role="status" style="margin-right:auto"></output>
          <button type="button" class="secondary-button" data-dlg-close>${esc(en ? 'Cancel' : '取消')}</button>
          <button type="submit" class="primary-button">${esc(en ? 'Create Node' : '创建节点')}</button>
        </div>
      </form>`;
    body.querySelectorAll('[data-dlg-close]').forEach(b => { b.onclick = () => dlg.close('cancel'); });
    const form = $('skAddNodeForm');
    if (form) {
      form.onsubmit = async ev => {
        ev.preventDefault();
        const st = $('skAddNodeStatus');
        const path = $('skAddNodePath').value.trim();
        if (!/\.(md|txt)$/i.test(path)) {
          if (st) st.textContent = en ? 'Only .md or .txt files are supported' : '仅支持创建 .md 或 .txt 节点文件';
          return;
        }
        if (st) st.textContent = en ? 'Creating node…' : '正在创建节点…';
        try {
          const res = await postJson('/api/skills/node-file/save', {
            uid: skill.uid,
            path,
            content: $('skAddNodeContent').value,
            create: true,
          });
          const newBundle = { skill: res.skill, graph: res.graph, default_file: res.default_file };
          activeSkillUid = res.skill.uid;
          activeGraphBundle = newBundle;
          skState.graphCache.set(res.skill.uid, newBundle);
          selectedNodePath = res.saved_file?.path || path;
          setLoadedFileState(res.saved_file);
          editorDirty = false;
          detailViewMode = 'editor';
          dlg.close('created');
          await refreshCatalogInMemory(res.skill.uid);
          renderHubWorkspace(en ? `✓ Created ${selectedNodePath}` : `✓ 已新增节点 ${selectedNodePath}`);
        } catch (err) {
          if (st) st.textContent = (en ? 'Create failed: ' : '创建失败：') + err.message;
        }
      };
    }
    dlg.showModal?.();
  }

  async function runOneClickBacktest(s) {
    const out = $('mySkillBtResult');
    const en = isEn();
    if (!confirm(en ? 'Run backtest directly with this Skill?' : '确认使用该 Skill 直接运行回测吗？')) return;
    if (out) out.innerHTML = `<p>${esc(en ? 'Preparing and running backtest (may take 1–3 minutes)…' : '正在准备并执行回测，可能需要 1–3 分钟…')}</p>`;
    try {
      const catHint = ['strategy_skill', 'factor_skill', 'data_analysis_skill'].includes(s.category) ? s.category : '';
      const r = await postJson('/api/my-skills/backtest', { name: s.name, skill_category: catHint });
      if (out) {
        out.innerHTML = `<div>${r.backtest_success ? (en ? '✅ Backtest completed' : '✅ 回测完成') : (en ? '⚠️ Backtest did not pass' : '⚠️ 回测未通过')}</div>
          ${r.summary_markdown ? `<div>${esc(r.summary_markdown).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')}</div>` : ''}
          ${r.backtest_action ? `<button type="button" id="mySkillOpenBt" class="primary-button" style="margin-top:8px">${esc(en ? 'View Full Backtest Results' : '查看完整回测结果')}</button>` : ''}`;
      }
      const open = $('mySkillOpenBt');
      if (open) {
        open.onclick = () => {
          const action = r.backtest_action || {};
          if (window.BacktestWorkflow?.openConstructedArtifact) void window.BacktestWorkflow.openConstructedArtifact(action);
          else window.navigateWorkspace?.(action.target_route || 'models');
        };
      }
    } catch (err) {
      if (out) out.innerHTML = `<p style="color:var(--red,#e11d48)">${esc((en ? 'Backtest failed: ' : '回测失败：') + err.message)}</p>`;
    }
  }

  /* ===================== Strict Folder-Only Import (`Folder Name = Skill Name`) ===================== */
  function readFileText(file) {
    if (typeof file?.text === 'function') {
      return file.text();
    }
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onerror = () => reject(new Error((isEn() ? 'Failed to read: ' : '读取失败：') + file.name));
      fr.onload = () => resolve(String(fr.result || ''));
      fr.readAsText(file, 'utf-8');
    });
  }

  async function importFolder(fileList) {
    const state = $('mySkillState');
    const en = isEn();
    const list = Array.from(fileList || []);
    const dirInput = $('mySkillImportDir');
    if (dirInput) dirInput.value = '';
    if (!list.length) return;
    if (state) state.textContent = en ? 'Reading folder…' : '正在读取文件夹…';
    try {
      const allowedExt = /\.(md|py|json|txt|ya?ml|csv|toml)$/i;
      let topFolder = '';
      let hasRootSkillMd = false;
      const files = [];

      for (const f of list) {
        if (/\.zip$/i.test(f.name || '')) {
          throw new Error(en ? 'Only Skill folders are supported (ZIP files are not supported).' : '仅支持导入 Skill 文件夹，不支持 ZIP 或单文件导入');
        }
        const rawRel = String(f.webkitRelativePath || f.relativePath || '').replace(/\\/g, '/').replace(/^\/+/, '').trim();
        if (!rawRel || !rawRel.includes('/')) {
          throw new Error(en ? 'Please select a Skill folder containing SKILL.md.' : '请选择包含 SKILL.md 的文件夹进行导入');
        }
        const segs = rawRel.split('/').filter(Boolean);
        if (segs.length < 2) {
          throw new Error(en ? 'Please select a Skill folder containing SKILL.md.' : '请选择包含 SKILL.md 的文件夹进行导入');
        }
        if (segs.slice(1).some(part => part.startsWith('.') || part === '__pycache__')) {
          continue;
        }
        const folderSeg = segs[0];
        if (!topFolder) topFolder = folderSeg;
        else if (topFolder !== folderSeg) {
          throw new Error(en ? 'Please import one Skill folder at a time.' : '请一次选择一个包含 SKILL.md 的文件夹进行导入');
        }
        if (segs.length === 2 && segs[1].toLowerCase() === 'skill.md') {
          hasRootSkillMd = true;
        }
        if (!allowedExt.test(segs[segs.length - 1])) {
          continue;
        }
        if (Number(f.size || 0) > 512 * 1024) {
          throw new Error((en ? 'File exceeds 512KB: ' : '单个文件超过 512KB：') + f.name);
        }
        files.push({ path: segs.join('/'), content: await readFileText(f) });
      }

      if (!topFolder || !hasRootSkillMd) {
        throw new Error(en ? 'The selected folder root must contain SKILL.md.' : '导入的文件夹根目录必须包含 SKILL.md');
      }

      if (state) state.textContent = en ? 'Importing folder…' : '正在导入文件夹…';
      const s = await postJson('/api/my-skills/import', {
        folder_name: topFolder,
        files,
      });
      if (activeCategory === 'official' || activeCategory === 'service') activeCategory = 'all';
      const targetUid = `user:${s.name}`;
      await refreshCatalogInMemory(targetUid);
      applyLocalFilterAndRender(targetUid);
      if (state) state.textContent = en ? `✓ Imported local Skill "${s.title}"` : `✓ 已导入本地 Skill「${s.title}」`;
    } catch (err) {
      if (state) state.textContent = (en ? 'Import failed: ' : '导入失败：') + err.message;
    }
  }

  /* ===================== Instant Preload & Entrypoints ===================== */
  window.preloadSkillsHub = () => {
    if (skState.allItems.length || skState.inflightPromise) {
      return skState.inflightPromise || Promise.resolve(skState.allItems);
    }
    return fetchCatalogData({ force: false, silent: true });
  };

  async function loadRemoteSkills(context = {}) {
    mount();
    const wantedSkill = context && context.skill ? String(context.skill) : null;
    if (context && context.category) {
      activeCategory = context.category;
    } else if (wantedSkill) {
      activeCategory = 'all';
    }

    if (skState.allItems.length && !context?.force) {
      await applyLocalFilterAndRender(wantedSkill || activeSkillUid);
      if (Date.now() - skState.lastLoadedAt > 120000) {
        void fetchCatalogData({ force: false, silent: true });
      }
      return;
    }

    await fetchCatalogData({
      force: Boolean(context?.force),
      silent: false,
      selectUidOrId: wantedSkill || activeSkillUid,
    });
  }

  const scheduleSkillsPreload = () => {
    window.setTimeout(() => { void window.preloadSkillsHub(); }, 450);
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', scheduleSkillsPreload, { once: true });
  } else {
    scheduleSkillsPreload();
  }

  window.addEventListener?.('rooftop:market-item-collected', ev => {
    skState.allItems = [];
    skState.lastLoadedAt = 0;
    const hostEl = $('skillsView');
    if (hostEl && hostEl.classList?.contains?.('active')) {
      const uid = ev?.detail?.user_skill_uid || activeSkillUid;
      void fetchCatalogData({ force: true, silent: true, selectUidOrId: uid });
    }
  });

  window.openSkillInHub = (skillId, categoryHint = '') => {
    window.navigateWorkspace?.('skills', { skill: skillId, category: categoryHint });
    return loadRemoteSkills({ skill: skillId, category: categoryHint });
  };
  window.loadRemoteSkills = loadRemoteSkills;
})();
