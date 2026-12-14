/* RoofTop Lab — Fixed K-Line Board, Pixel-Aligned Y-Axis & Causal Point-in-Time Hover Chip Distribution
 * Loaded with `defer` right after `app.js`. Upgrades `window.renderChart` for both Overview (`#chart`),
 * Dedicated K-Line Board (`#marketquoteView #mq_chart`), and Strategy Fund K-lines (`#sf_*_chart`).
 */
(() => {
  'use strict';

  const Y_AXIS_GEOMETRY = Object.freeze({
    top: 8,
    bottom: 28,
    height: 340,
    plotHeight: 304, // height - top - bottom
  });

  const PERIOD_BASE_TURNOVER = Object.freeze({
    time: 0.016,
    '5d': 0.018,
    '1m': 0.016,
    '5m': 0.022,
    '15m': 0.028,
    '30m': 0.034,
    '60m': 0.042,
    '120m': 0.048,
    '1d': 0.055,
    '1w': 0.14,
    '1mo': 0.24,
    '1q': 0.30,
    '1y': 0.35,
  });

  const CHECKPOINT_STRIDE = 32;
  const STAT_BINS = 192;
  const SCRATCH_WEIGHTS = new Float64Array(512);
  const seriesCacheMap = typeof WeakMap === 'function' ? new WeakMap() : null;

  function causalStatBounds(causalMin, causalMax) {
    const rawSpan = Math.max(causalMax - causalMin, Math.abs(causalMax) * 0.02, 1e-3);
    const exp = Math.floor(Math.log2(rawSpan));
    const quantum = Math.max(1e-6, Math.pow(2, exp) * 0.25);
    const statMin = Math.floor((causalMin - rawSpan * 0.05) / quantum) * quantum;
    const statMax = Math.ceil((causalMax + rawSpan * 0.05) / quantum) * quantum;
    return { statMin, statMax: statMax > statMin ? statMax : statMin + quantum };
  }

  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);

  const getGlobalState = () => {
    if (typeof state !== 'undefined' && state) return state;
    if (typeof globalThis !== 'undefined' && globalThis.state) return globalThis.state;
    return { period: '1d', chartWindow: null, colorConvention: 'redUp', chartDrag: null };
  };

  const escHtml = value => {
    if (typeof safe === 'function') return safe(value);
    return String(value ?? '').replace(/[&<>'"]/g, ch => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      "'": '&#39;',
      '"': '&quot;',
    }[ch]));
  };

  const fmtMoney = (value, digits = 2) => {
    if (typeof money === 'function') return money(value, digits);
    const n = Number(value);
    if (!Number.isFinite(n)) return '—';
    return n.toLocaleString('zh-CN', {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
  };

  const fmtCompact = value => {
    if (typeof compactNumber === 'function') return compactNumber(value);
    if (value == null || !Number.isFinite(Number(value))) return '--';
    const n = Number(value);
    const a = Math.abs(n);
    if (a >= 1e8) return `${(n / 1e8).toFixed(2)}亿`;
    if (a >= 1e4) return `${(n / 1e4).toFixed(2)}万`;
    return fmtMoney(n, 0);
  };

  const fmtSigned = value => {
    if (typeof signed === 'function') return signed(value);
    return value == null || !Number.isFinite(Number(value))
      ? '--'
      : `${Number(value) >= 0 ? '+' : ''}${Number(value).toFixed(2)}%`;
  };

  const resolveThemeColor = (name, fallback) => {
    if (typeof chartThemeColor === 'function') return chartThemeColor(name, fallback);
    if (typeof getComputedStyle === 'function' && typeof document !== 'undefined' && document.documentElement) {
      return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
    }
    return fallback;
  };

  const resolveTrendColor = value => {
    if (typeof chartTrendColor === 'function') return chartTrendColor(value);
    const conv = getGlobalState().colorConvention || 'redUp';
    const up = conv === 'redUp' ? resolveThemeColor('--red', '#c83144') : resolveThemeColor('--green', '#087e5c');
    const dn = conv === 'redUp' ? resolveThemeColor('--green', '#087e5c') : resolveThemeColor('--red', '#c83144');
    return Number(value) >= 0 ? up : dn;
  };

  const formatBarTimestamp = raw => {
    const s = String(raw ?? '').trim();
    if (!s) return '—';
    if (s.includes('T')) return s.replace('T', ' ').slice(0, 16);
    return s.length > 16 ? s.slice(0, 16) : s;
  };

  function priceToY(
    price,
    minPrice,
    maxPrice,
    top = Y_AXIS_GEOMETRY.top,
    plotHeight = Y_AXIS_GEOMETRY.plotHeight
  ) {
    const span = (maxPrice - minPrice) || 1;
    return top + (maxPrice - Number(price)) * plotHeight / span;
  }

  function computeVisibleYAxis(visibleSeries, lines = null) {
    const levels = lines
      ? [lines.cost, lines.stop_loss, lines.take_profit].filter(v => Number.isFinite(Number(v))).map(Number)
      : [];
    const lows = [];
    const highs = [];
    for (let i = 0; i < visibleSeries.length; i++) {
      const p = visibleSeries[i];
      const c = Number(p?.close ?? 0);
      const l = Number(p?.low);
      const h = Number(p?.high);
      lows.push(Number.isFinite(l) ? l : c);
      highs.push(Number.isFinite(h) ? h : c);
    }
    let min = lows.length ? Math.min(...lows, ...levels) : (levels.length ? Math.min(...levels) : 0);
    let max = highs.length ? Math.max(...highs, ...levels) : (levels.length ? Math.max(...levels) : 1);
    const padding = Math.max((max - min) * 0.05, Math.abs(max) * 0.003, 0.001);
    min -= padding;
    max += padding;
    return {
      min,
      max,
      top: Y_AXIS_GEOMETRY.top,
      bottom: Y_AXIS_GEOMETRY.bottom,
      height: Y_AXIS_GEOMETRY.height,
      plotHeight: Y_AXIS_GEOMETRY.plotHeight,
      y: val => priceToY(val, min, max, Y_AXIS_GEOMETRY.top, Y_AXIS_GEOMETRY.plotHeight),
    };
  }

  /* ===================== Causal Point-in-Time Chip Profile Engine (<0.4ms hover) ===================== */

  function distributeTriangularBar(density, gridMin, step, low, high, typical, alpha) {
    const nBins = density.length;
    const keep = 1 - alpha;
    for (let i = 0; i < nBins; i++) {
      density[i] *= keep;
    }
    if (!(step > 0) || nBins <= 0) return;

    const bLow = clamp(Math.floor((low - gridMin) / step), 0, nBins - 1);
    const bHigh = clamp(Math.floor((high - gridMin) / step), bLow, nBins - 1);
    if (bLow === bHigh || high <= low + 1e-12) {
      density[bLow] += alpha;
      return;
    }

    const spanLeft = Math.max(typical - low, 1e-9);
    const spanRight = Math.max(high - typical, 1e-9);
    let wSum = 0;
    const count = bHigh - bLow + 1;
    const tmpW = count <= SCRATCH_WEIGHTS.length ? SCRATCH_WEIGHTS : new Float64Array(count);
    for (let k = 0; k < count; k++) {
      const center = gridMin + (bLow + k + 0.5) * step;
      const w = center <= typical
        ? Math.max(0.05, 1 - ((typical - center) / spanLeft) * 0.85)
        : Math.max(0.05, 1 - ((center - typical) / spanRight) * 0.85);
      tmpW[k] = w;
      wSum += w;
    }
    const inv = alpha / (wSum || 1);
    for (let k = 0; k < count; k++) {
      density[bLow + k] += tmpW[k] * inv;
    }
  }

  function getOrCreateCausalCache(fullSeries, period) {
    const cacheKeyPeriod = String(period || '1d');
    if (seriesCacheMap && typeof fullSeries === 'object' && fullSeries !== null) {
      let entry = seriesCacheMap.get(fullSeries);
      if (!entry || entry.period !== cacheKeyPeriod) {
        entry = {
          period: cacheKeyPeriod,
          hydratedTo: -1,
          opens: [],
          highs: [],
          lows: [],
          closes: [],
          weights: [],
          turnovers: [],
          weightEmas: [],
          hasWeightPrefix: [],
          rawMins: [],
          rawMaxs: [],
          checkpoints: new Map(), // checkpointEndIdx -> { endIdx, statMin, statMax, density }
          lru: new Map(),
        };
        seriesCacheMap.set(fullSeries, entry);
      }
      return entry;
    }
    return null;
  }

  function hydrateCausalPrefix(cache, fullSeries, targetIdx) {
    while (cache.hydratedTo < targetIdx) {
      const i = cache.hydratedTo + 1;
      const row = fullSeries[i] || {};
      const cRaw = Number(row.close);
      const c = Number.isFinite(cRaw) ? cRaw : 0;
      const oRaw = Number(row.open);
      const o = Number.isFinite(oRaw) ? oRaw : c;
      const hRaw = Number(row.high);
      const h = Number.isFinite(hRaw) ? Math.max(hRaw, o, c) : Math.max(o, c);
      const lRaw = Number(row.low);
      const l = Number.isFinite(lRaw) ? Math.min(lRaw, o, c) : Math.min(o, c);
      const vol = Number(row.volume);
      const amt = Number(row.amount);
      const w = Number.isFinite(vol) && vol > 0 ? vol : (Number.isFinite(amt) && amt > 0 ? amt : 0);
      const trRaw = Number(row.turnover_rate);
      const tr = Number.isFinite(trRaw) && trRaw > 0 ? trRaw : NaN;

      const prevEma = i > 0 ? cache.weightEmas[i - 1] : 0;
      const nextEma = w > 0 ? (prevEma <= 0 ? w : 0.92 * prevEma + 0.08 * w) : prevEma;
      const prevHasW = i > 0 ? cache.hasWeightPrefix[i - 1] : false;
      const hasW = prevHasW || w > 0 || Number.isFinite(tr);

      cache.opens[i] = o;
      cache.highs[i] = h;
      cache.lows[i] = l;
      cache.closes[i] = c;
      cache.weights[i] = w;
      cache.turnovers[i] = tr;
      cache.weightEmas[i] = nextEma;
      cache.hasWeightPrefix[i] = hasW;
      cache.rawMins[i] = i > 0 ? Math.min(cache.rawMins[i - 1], l) : l;
      cache.rawMaxs[i] = i > 0 ? Math.max(cache.rawMaxs[i - 1], h) : h;
      cache.hydratedTo = i;
    }
  }

  function computeBarAlpha(i, tr, w, weightEma, baseAlpha) {
    if (i === 0) return 1.0;
    if (Number.isFinite(tr) && tr > 0) {
      return clamp(tr / 100, 0.015, 0.35);
    }
    if (w > 0 && weightEma > 0) {
      const relVol = clamp(w / weightEma, 0.35, 2.8);
      return clamp(baseAlpha * relVol, 0.015, 0.35);
    }
    return clamp(baseAlpha, 0.015, 0.35);
  }

  /**
   * Strictly causal point-in-time chip profile at `targetAbsIndex` (`0 .. targetAbsIndex`).
   * Never reads `fullSeries[k]` for any `k > targetAbsIndex`.
   */
  function computeChipProfileAt(
    fullSeries,
    targetAbsIndex,
    minPrice,
    maxPrice,
    bins = 96,
    period = '1d'
  ) {
    if (!fullSeries || typeof fullSeries !== 'object') {
      throw new Error('fullSeries must be a non-empty array');
    }
    let idx = Number(targetAbsIndex);
    if (!Number.isFinite(idx)) {
      idx = fullSeries.length - 1;
    } else {
      idx = Math.trunc(idx);
      if (idx < 0) idx = fullSeries.length + idx;
    }
    if (idx < 0) idx = 0;

    const cleanBins = clamp(Math.trunc(Number(bins) || 96), 16, 320);
    const cleanPeriod = String(period || '1d');
    const baseAlpha = PERIOD_BASE_TURNOVER[cleanPeriod] || 0.055;
    const cache = getOrCreateCausalCache(fullSeries, cleanPeriod);

    if (cache) {
      // Only hydrate [0 .. idx]; NEVER touches indices > idx!
      hydrateCausalPrefix(cache, fullSeries, idx);
    }

    const causalMin = cache ? cache.rawMins[idx] : Number(fullSeries[0]?.low ?? 0);
    const causalMax = cache ? cache.rawMaxs[idx] : Number(fullSeries[0]?.high ?? 1);
    const { statMin, statMax } = causalStatBounds(causalMin, causalMax);
    const statBins = Math.max(STAT_BINS, cleanBins * 2);
    const statStep = (statMax - statMin) / statBins || 1e-6;

    const visMin = Number.isFinite(Number(minPrice)) ? Number(minPrice) : statMin;
    const visMax = Number.isFinite(Number(maxPrice)) && Number(maxPrice) > visMin
      ? Number(maxPrice)
      : (statMax > visMin ? statMax : visMin + 0.002);

    const lruKey = `${idx}|${visMin.toFixed(6)}|${visMax.toFixed(6)}|${cleanBins}`;
    if (cache && cache.lru.has(lruKey)) {
      return cache.lru.get(lruKey);
    }

    let statDensity = null;
    let startFrom = 0;

    if (cache && statBins === STAT_BINS) {
      // Check nearest causal checkpoint <= idx that shares the exact same [statMin, statMax]
      for (let cpEnd = ((idx + 1) >> 5) * CHECKPOINT_STRIDE - 1; cpEnd >= CHECKPOINT_STRIDE - 1; cpEnd -= CHECKPOINT_STRIDE) {
        const cp = cache.checkpoints.get(cpEnd);
        if (cp && cp.statMin === statMin && cp.statMax === statMax) {
          statDensity = new Float64Array(cp.density);
          startFrom = cp.endIdx + 1;
          break;
        }
      }
    }

    if (!statDensity) {
      statDensity = new Float64Array(statBins);
      startFrom = 0;
    }

    if (cache) {
      const { opens, highs, lows, closes, weights, turnovers, weightEmas } = cache;
      for (let i = startFrom; i <= idx; i++) {
        const lowI = lows[i];
        const highI = highs[i];
        const openI = opens[i];
        const closeI = closes[i];
        const typicalI = clamp((openI + highI + lowI + 2 * closeI) / 5, lowI, highI);
        const alpha = computeBarAlpha(i, turnovers[i], weights[i], weightEmas[i], baseAlpha);
        distributeTriangularBar(statDensity, statMin, statStep, lowI, highI, typicalI, alpha);

        if (statBins === STAT_BINS && ((i + 1) & (CHECKPOINT_STRIDE - 1)) === 0 && !cache.checkpoints.has(i)) {
          const bAtI = causalStatBounds(cache.rawMins[i], cache.rawMaxs[i]);
          if (bAtI.statMin === statMin && bAtI.statMax === statMax) {
            cache.checkpoints.set(i, {
              endIdx: i,
              statMin,
              statMax,
              density: new Float64Array(statDensity),
            });
          }
        }
      }
    } else {
      let weightEma = 0;
      for (let i = 0; i <= idx; i++) {
        const row = fullSeries[i] || {};
        const c = Number(row.close || 0);
        const o = Number.isFinite(Number(row.open)) ? Number(row.open) : c;
        const h = Number.isFinite(Number(row.high)) ? Math.max(Number(row.high), o, c) : Math.max(o, c);
        const l = Number.isFinite(Number(row.low)) ? Math.min(Number(row.low), o, c) : Math.min(o, c);
        const vol = Number(row.volume);
        const amt = Number(row.amount);
        const w = Number.isFinite(vol) && vol > 0 ? vol : (Number.isFinite(amt) && amt > 0 ? amt : 0);
        if (w > 0) weightEma = weightEma <= 0 ? w : 0.92 * weightEma + 0.08 * w;
        const tr = Number(row.turnover_rate);
        const typicalI = clamp((o + h + l + 2 * c) / 5, l, h);
        const alpha = computeBarAlpha(i, tr, w, weightEma, baseAlpha);
        distributeTriangularBar(statDensity, statMin, statStep, l, h, typicalI, alpha);
      }
    }

    const point = fullSeries[idx] || {};
    const closePrice = cache ? cache.closes[idx] : Number(point.close || 0);
    const hasTurnoverWeight = cache
      ? Boolean(cache.hasWeightPrefix[idx])
      : true;

    let totalMass = 0;
    for (let i = 0; i < statBins; i++) totalMass += statDensity[i];
    if (!(totalMass > 0)) totalMass = 1;

    let weightedSum = 0;
    let profitMass = 0;
    for (let i = 0; i < statBins; i++) {
      const m = statDensity[i];
      if (!(m > 0)) continue;
      const binLo = statMin + i * statStep;
      const binHi = binLo + statStep;
      weightedSum += (binLo + 0.5 * statStep) * m;
      if (closePrice >= binHi) {
        profitMass += m;
      } else if (closePrice > binLo) {
        profitMass += m * ((closePrice - binLo) / statStep);
      }
    }
    const avgCost = weightedSum / totalMass;
    const profitRatioPct = clamp((profitMass / totalMass) * 100, 0, 100);

    const quantile = q => {
      const target = clamp(q, 0, 1) * totalMass;
      let acc = 0;
      for (let i = 0; i < statBins; i++) {
        const m = statDensity[i];
        const prev = acc;
        acc += m;
        if (acc >= target && m > 0) {
          const frac = clamp((target - prev) / m, 0, 1);
          return statMin + (i + frac) * statStep;
        }
      }
      return statMin + (statBins - 0.5) * statStep;
    };

    const p70 = [quantile(0.15), quantile(0.85)];
    const p90 = [quantile(0.05), quantile(0.95)];
    const concentration = range => ((range[1] - range[0]) / Math.max((range[1] + range[0]) / 2, 1e-6)) * 100;
    const c70 = concentration(p70);
    const c90 = concentration(p90);

    // Project onto visible Y-axis [visMin, visMax] so every horizontal chip bar aligns 1:1 with K-line Y-axis
    const visStep = (visMax - visMin) / cleanBins || 1e-6;
    const visVolumes = new Float64Array(cleanBins);
    for (let i = 0; i < statBins; i++) {
      const m = statDensity[i];
      if (!(m > 0)) continue;
      const sLo = statMin + i * statStep;
      const sHi = sLo + statStep;
      if (sHi <= visMin || sLo >= visMax) continue;
      const oLo = Math.max(sLo, visMin);
      const oHi = Math.min(sHi, visMax);
      if (oHi <= oLo) continue;
      const bStart = clamp(Math.floor((oLo - visMin) / visStep), 0, cleanBins - 1);
      const bEnd = clamp(Math.floor((oHi - 1e-12 - visMin) / visStep), bStart, cleanBins - 1);
      for (let b = bStart; b <= bEnd; b++) {
        const vLo = visMin + b * visStep;
        const vHi = vLo + visStep;
        const seg = Math.max(0, Math.min(oHi, vHi) - Math.max(oLo, vLo));
        if (seg > 0) {
          visVolumes[b] += m * (seg / statStep);
        }
      }
    }

    let maxVolume = 0;
    const profile = new Array(cleanBins);
    for (let b = 0; b < cleanBins; b++) {
      const v = visVolumes[b];
      if (v > maxVolume) maxVolume = v;
      const price = visMin + (b + 0.5) * visStep;
      profile[b] = {
        price,
        volume: v,
        y: priceToY(price, visMin, visMax),
        isProfit: price <= closePrice,
      };
    }
    if (!(maxVolume > 0)) maxVolume = 1;

    const result = {
      atIndex: idx,
      asOfTime: String(point.time ?? point.bar_time ?? point.trade_date ?? ''),
      closePrice,
      closeY: priceToY(closePrice, visMin, visMax),
      avgCost,
      avgCostY: priceToY(avgCost, visMin, visMax),
      profitRatioPct,
      lockedRatioPct: 100 - profitRatioPct,
      ranges: { p70, p90 },
      c70,
      c90,
      minPrice: visMin,
      maxPrice: visMax,
      maxVolume,
      hasTurnoverWeight,
      profile,
    };

    if (cache) {
      if (cache.lru.size >= 128) {
        const oldestKey = cache.lru.keys().next().value;
        cache.lru.delete(oldestKey);
      }
      cache.lru.set(lruKey, result);
    }
    return result;
  }

  /* ===================== SVG & Footer Rendering Helpers ===================== */

  function renderChipBarsInnerSvg(chips, chipX, chipMax, chipBarHeight, upColor, downColor) {
    let barsSvg = '';
    const list = chips.profile;
    const maxV = chips.maxVolume || 1;
    for (let i = 0; i < list.length; i++) {
      const item = list[i];
      if (!(item.volume > 0)) continue;
      const w = (item.volume / maxV) * chipMax;
      if (w < 0.25) continue;
      const color = item.price <= chips.closePrice ? upColor : downColor;
      const cls = item.price <= chips.closePrice ? 'chip-bar is-profit' : 'chip-bar is-locked';
      barsSvg += `<rect class="${cls}" x="${chipX}" y="${(item.y - chipBarHeight / 2).toFixed(2)}" width="${w.toFixed(2)}" height="${chipBarHeight.toFixed(2)}" fill="${color}"/>`;
    }
    return barsSvg;
  }

  function renderChipPriceTagInnerSvg(closePrice, py, sideWidth, chipAxisX, digits) {
    const label = fmtMoney(closePrice, digits);
    const pillX = Math.max(2, chipAxisX - 2);
    const pillW = Math.max(40, sideWidth - pillX - 2);
    const pillH = 15;
    const pillY = clamp(py - pillH / 2, 1, Y_AXIS_GEOMETRY.height - Y_AXIS_GEOMETRY.bottom - pillH + 4);
    return `<rect class="chip-price-pill-bg" x="${pillX}" y="${pillY.toFixed(2)}" width="${pillW}" height="${pillH}" rx="3"/><text class="chip-price-pill-text" x="${pillX + 4}" y="${(pillY + 10.5).toFixed(2)}">${escHtml(label)}</text>`;
  }

  function buildChipFooterHtml(chips, isCursorTracking, upColor, downColor, pxDigits) {
    const modeClass = isCursorTracking ? 'chip-mode-pill is-tracking' : 'chip-mode-pill is-latest';
    const modeText = isCursorTracking ? '指针跟随' : '当前可视末根';
    const stampText = formatBarTimestamp(chips.asOfTime);
    const profitPct = chips.profitRatioPct.toFixed(1);
    const lockedPct = chips.lockedRatioPct.toFixed(1);
    return `<div class="chip-footer-head"><strong class="chip-footer-title">${chips.hasTurnoverWeight ? '筹码分布（换手衰减）' : '筹码分布（驻留衰减）'}</strong><span class="${modeClass}">${modeText}</span></div>` +
      `<div class="chip-timestamp-box"><small>筹码时刻</small><strong data-chip-timestamp="${escHtml(stampText)}">${escHtml(stampText)}</strong></div>` +
      `<div class="chip-profit-meter"><div class="chip-profit-label-row"><span>获利 <b style="color:${upColor}">${profitPct}%</b></span><span>套牢 <b style="color:${downColor}">${lockedPct}%</b></span></div>` +
      `<div class="chip-profit-track"><div class="chip-profit-fill" style="width:${profitPct}%;background:${upColor}"></div><div class="chip-profit-fill" style="width:${lockedPct}%;background:${downColor};opacity:0.68"></div></div></div>` +
      `<div class="chip-metrics-list">` +
      `<div class="chip-metric-row"><span>当期收盘</span><strong>${fmtMoney(chips.closePrice, pxDigits)}</strong></div>` +
      `<div class="chip-metric-row"><span>平均成本</span><strong>${fmtMoney(chips.avgCost, pxDigits)}</strong></div>` +
      `<div class="chip-metric-row"><span>70%区间</span><strong>${fmtMoney(chips.ranges.p70[0], pxDigits)}–${fmtMoney(chips.ranges.p70[1], pxDigits)}</strong></div>` +
      `<div class="chip-metric-row"><span>70%集中度</span><strong>${chips.c70.toFixed(1)}%</strong></div>` +
      `<div class="chip-metric-row"><span>90%区间</span><strong>${fmtMoney(chips.ranges.p90[0], pxDigits)}–${fmtMoney(chips.ranges.p90[1], pxDigits)}</strong></div>` +
      `<div class="chip-metric-row"><span>90%集中度</span><strong>${chips.c90.toFixed(1)}%</strong></div>` +
      `</div>`;
  }

  function syncChipSurfaceAlignment(query) {
    if (typeof query !== 'function') return;
    const priceSurface = query('#priceMainSurface');
    const chipBox = query('#chipSurfaceBox');
    if (!priceSurface || !chipBox) return;

    const applyHeight = () => {
      const rectH = typeof priceSurface.getBoundingClientRect === 'function'
        ? priceSurface.getBoundingClientRect().height
        : 0;
      const targetH = Math.round(rectH || priceSurface.offsetHeight || Y_AXIS_GEOMETRY.height);
      if (targetH > 0 && chipBox.style) {
        const px = `${targetH}px`;
        if (chipBox.style.height !== px) {
          chipBox.style.height = px;
          chipBox.style.minHeight = px;
          chipBox.style.maxHeight = px;
        }
      }
    };

    applyHeight();

    if (typeof ResizeObserver === 'function' && priceSurface._klineChipBoxTarget !== chipBox) {
      if (priceSurface._klineChipRo) {
        try { priceSurface._klineChipRo.disconnect(); } catch (_) {}
      }
      try {
        const ro = new ResizeObserver(() => applyHeight());
        ro.observe(priceSurface);
        priceSurface._klineChipRo = ro;
        priceSurface._klineChipBoxTarget = chipBox;
      } catch (_) {}
    }
  }

  function renderHoverStatsFallback(point, absoluteIndex, payload, context = null) {
    if (typeof hoverStats === 'function') {
      hoverStats(point, absoluteIndex, payload, context);
      return;
    }
    const query = context?.query || (sel => (typeof document !== 'undefined' ? document.querySelector(sel) : null));
    const chartState = context?.state || getGlobalState();
    const statsEl = query('#chartHoverStats');
    if (!statsEl || !point) return;
    const full = payload.series || [];
    const turnover = point.turnover_rate ?? (absoluteIndex === full.length - 1 ? payload.quote?.turnover_rate : null);
    const rangeStart = chartState.chartWindow?.start || 0;
    const baseClose = Number(full[rangeStart]?.close);
    const cumulative = baseClose ? (Number(point.close) / baseClose - 1) * 100 : null;
    const amountPrefix = point.amount_estimated ? '≈' : '';
    const isFund = ['STRATEGY_FUND', 'STRATEGY_PORTFOLIO'].includes(payload.asset?.asset_type);
    const pxDigits = Math.abs(Number(point.close || 0)) >= 1000 ? 2 : 3;
    const pxUnit = isFund ? '¥' : '';
    statsEl.innerHTML = `<strong>${escHtml(String(point.time).replace('T', ' ').slice(0, 19))}</strong>` +
      `<span>${isFund ? '日涨跌' : '涨跌幅'} <b style="color:${resolveTrendColor(point.change_pct)}">${fmtSigned(point.change_pct)}</b></span>` +
      `<span>开 <b>${pxUnit}${fmtMoney(point.open, pxDigits)}</b></span>` +
      `<span>高 <b>${pxUnit}${fmtMoney(point.high, pxDigits)}</b></span>` +
      `<span>低 <b>${pxUnit}${fmtMoney(point.low, pxDigits)}</b></span>` +
      `<span>收 <b>${pxUnit}${fmtMoney(point.close, pxDigits)}</b></span>` +
      `${isFund ? '' : `<span>换 <b>${turnover == null ? '--' : Number(turnover).toFixed(2) + '%'}</b></span>`}` +
      `<span>量 <b>${fmtCompact(point.volume)}</b></span>` +
      `<span>额 <b>${amountPrefix}${point.amount ? fmtCompact(point.amount) : '--'}</b></span>` +
      `<span>区间涨幅 <b style="color:${resolveTrendColor(cumulative)}">${fmtSigned(cumulative)}</b></span>`;
  }

  function renderIndicatorSvgFallback(series, scale, kind, upColor, downColor) {
    if (typeof indicatorSvg === 'function') {
      return indicatorSvg(series, scale, kind, upColor, downColor);
    }
    const { width, height, left, right, x } = scale;
    const plotRight = width - right;
    const plotWidth = plotRight - left;
    const innerTop = 18;
    const innerBottom = 8;
    const innerHeight = height - innerTop - innerBottom;
    let content = '';
    let labels = '';
    if (kind === 'amount' && series.every(p => p.amount == null)) {
      return `<div class="indicator-panel"><svg viewBox="0 0 ${width} ${height}"><text x="${left}" y="18">成交额 · 暂无可靠数据</text></svg></div>`;
    }
    if (kind === 'amount') {
      const values = series.map(p => Number(p.amount || 0));
      const max = Math.max(...values, 1);
      const bar = Math.max(1, Math.min(8, (plotWidth / series.length) * 0.72));
      content = series.map((p, i) => {
        const h = (values[i] / max) * innerHeight;
        const color = Number(p.close) >= Number(p.open) ? upColor : downColor;
        return `<rect x="${x(i) - bar / 2}" y="${height - innerBottom - h}" width="${bar}" height="${h}" fill="${color}" opacity=".72"/>`;
      }).join('');
      labels = `<text x="${left}" y="11">成交额　峰值 ${fmtCompact(max)}</text>`;
    } else if (kind === 'kdj') {
      const values = series.flatMap(p => [Number(p.kdj_k ?? 50), Number(p.kdj_d ?? 50), Number(p.kdj_j ?? 50)]);
      const min = Math.min(-20, ...values);
      const max = Math.max(120, ...values);
      const yy = v => innerTop + ((max - v) * innerHeight) / (max - min || 1);
      const line = (key, color) => `<polyline fill="none" stroke="${color}" stroke-width="1.2" points="${series.map((p, i) => `${x(i)},${yy(Number(p[key] ?? 50))}`).join(' ')}"/>`;
      content = `<line class="indicator-grid" x1="${left}" y1="${yy(80)}" x2="${plotRight}" y2="${yy(80)}"/><line class="indicator-grid" x1="${left}" y1="${yy(20)}" x2="${plotRight}" y2="${yy(20)}"/>${line('kdj_k', '#f5bc60')}${line('kdj_d', '#68a9ff')}${line('kdj_j', '#d889ff')}`;
      labels = `<text x="${left}" y="11">KDJ　<tspan fill="#f5bc60">K</tspan> <tspan fill="#68a9ff">D</tspan> <tspan fill="#d889ff">J</tspan></text>`;
    } else {
      const values = series.flatMap(p => [Number(p.macd_dif || 0), Number(p.macd_dea || 0), Number(p.macd_hist || 0)]);
      const min = Math.min(0, ...values);
      const max = Math.max(0, ...values);
      const yy = v => innerTop + ((max - v) * innerHeight) / (max - min || 1);
      const zero = yy(0);
      const bar = Math.max(1, Math.min(7, (plotWidth / series.length) * 0.62));
      const line = (key, color) => `<polyline fill="none" stroke="${color}" stroke-width="1.1" points="${series.map((p, i) => `${x(i)},${yy(Number(p[key] || 0))}`).join(' ')}"/>`;
      content = `<line class="indicator-grid" x1="${left}" y1="${zero}" x2="${plotRight}" y2="${zero}"/>${series.map((p, i) => {
        const value = Number(p.macd_hist || 0);
        const yv = yy(value);
        return `<rect x="${x(i) - bar / 2}" y="${Math.min(zero, yv)}" width="${bar}" height="${Math.max(1, Math.abs(zero - yv))}" fill="${value >= 0 ? upColor : downColor}" opacity=".7"/>`;
      }).join('')}${line('macd_dif', '#f5bc60')}${line('macd_dea', '#68a9ff')}`;
      labels = `<text x="${left}" y="11">MACD(12,26,9)　<tspan fill="#f5bc60">DIF</tspan> <tspan fill="#68a9ff">DEA</tspan></text>`;
    }
    return `<div class="indicator-panel"><svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">${labels}${content}<line class="linked-crosshair crosshair" y1="0" y2="${height}" visibility="hidden"/></svg></div>`;
  }

  function resolvePreservedHoverIndex(chartState, windowKey, full, windowState) {
    const h = chartState?._klineHover;
    if (!h || !h.active || h.key !== windowKey) return null;
    if (h.time) {
      for (let i = windowState.start; i < windowState.end; i++) {
        if (String(full[i]?.time || '') === h.time) {
          h.absIndex = i;
          return i;
        }
      }
    }
    if (Number.isInteger(h.absIndex) && h.absIndex >= windowState.start && h.absIndex < windowState.end) {
      return h.absIndex;
    }
    return null;
  }

  /* ===================== Upgraded Main K-Line & Vertically Aligned Chip Renderer ===================== */

  function renderKlineBoardChart(payload, context = null) {
    const query = context?.query || (selector => (typeof document !== 'undefined' ? document.querySelector(selector) : null));
    const chartState = context?.state || getGlobalState();
    const prefix = context?.prefix || '';
    const chartEl = query('#chart');
    if (!chartEl) return;

    const full = payload?.series || [];
    if (!full.length) {
      chartEl._lastChartSig = '';
      chartEl._lastChartHtml = '';
      chartEl.innerHTML = '<div class="empty-state">该周期暂无本地数据，请先刷新该标的。</div>';
      return;
    }

    const activePeriod = payload.period || chartState.period || '1d';
    const symbolKey = payload.asset?.symbol || 'ASSET';
    const windowKey = `${symbolKey}:${activePeriod}`;
    const defaultVisible = payload.chart_type === 'line'
      ? Math.min(full.length, activePeriod === '5d' ? 600 : 242)
      : Math.min(full.length, 90);
    const minSpan = Math.min(5, full.length);

    if (!chartState.chartWindow || chartState.chartWindow.key !== windowKey) {
      chartState.chartWindow = {
        key: windowKey,
        start: Math.max(0, full.length - defaultVisible),
        end: full.length,
      };
    }

    const windowState = chartState.chartWindow;
    windowState.end = Math.min(full.length, Math.max(minSpan, windowState.end));
    windowState.start = Math.max(0, Math.min(windowState.start, windowState.end - Math.min(2, full.length)));
    if (full.length === 1) {
      windowState.start = 0;
      windowState.end = 1;
    }

    const rawChartW = Math.round(chartEl.clientWidth || 0);
    const lastBar = full[full.length - 1] || {};
    const linesSig = payload.lines
      ? `${payload.lines.cost ?? ''},${payload.lines.stop_loss ?? ''},${payload.lines.take_profit ?? ''}`
      : '';
    const colorConv = getGlobalState().colorConvention || 'redUp';
    const themeKey = typeof document !== 'undefined' ? (document.documentElement?.dataset?.theme || '') : '';
    const chartSig = `${symbolKey}|${activePeriod}|${payload.chart_type || ''}|${full.length}|${lastBar.time ?? ''}|${lastBar.close ?? ''}|${lastBar.high ?? ''}|${lastBar.low ?? ''}|${lastBar.volume ?? ''}|${windowState.start}:${windowState.end}|${linesSig}|${rawChartW}|${colorConv}|${themeKey}`;
    if (chartEl._lastChartSig === chartSig && chartEl._lastChartHtml) {
      return;
    }
    const viewportW = typeof window !== 'undefined' && window.innerWidth ? window.innerWidth : (rawChartW || 1000);
    // Keep K-line and Chip Panel side-by-side down to 521px so IDE side-panes preserve horizontal side-by-side alignment!
    const isStackedBody = rawChartW > 0 && (viewportW <= 520 || rawChartW < 460);
    const isCompactSide = !isStackedBody && viewportW <= 860;

    const series = full.slice(windowState.start, windowState.end);
    const width = rawChartW > 0 ? Math.max(280, rawChartW) : 1000;
    const sideWidth = isStackedBody ? width : (isCompactSide ? 174 : 216);
    const columnGap = isCompactSide ? 6 : 8;
    const mainWidth = isStackedBody ? width : Math.max(260, width - sideWidth - columnGap);

    // STRICT VERTICAL PRICE-AXIS GEOMETRY: identical for #priceMainSurface AND #chipProfileSvg
    const { height, top, bottom, plotHeight } = Y_AXIS_GEOMETRY;
    const left = 58;
    const right = 8;
    const plotRight = mainWidth - right;
    const plotWidth = Math.max(1, plotRight - left);

    const yAxis = computeVisibleYAxis(series, payload.lines);
    const { min, max, y } = yAxis;
    const x = i => left + ((i + 0.5) * plotWidth) / Math.max(series.length, 1);

    const upColor = resolveTrendColor(1);
    const downColor = resolveTrendColor(-1);
    const axisDigits = max < 10 ? 3 : 2;
    const pxDigits = Math.abs(Number(series[series.length - 1]?.close || 0)) >= 1000 ? 2 : 3;

    // 1. Price K-line grid (8 horizontal price ticks spanning [top .. top + plotHeight] = [8 .. 312])
    let grid = '';
    for (let i = 0; i < 8; i++) {
      const gy = top + (i * plotHeight) / 7;
      const gv = max - (i * (max - min)) / 7;
      grid += `<line class="grid" x1="${left}" y1="${gy}" x2="${plotRight}" y2="${gy}"/><text class="y-axis-label" x="4" y="${gy + 3}">${fmtMoney(gv, axisDigits)}</text>`;
    }

    // 2. Price plot (line or candlestick + MA5)
    let plot = '';
    if (payload.chart_type === 'line') {
      const points = series.map((p, i) => `${x(i)},${y(Number(p.close))}`).join(' ');
      plot = `<polygon class="area" points="${left},${height - bottom} ${points} ${plotRight},${height - bottom}"/><polyline class="price-line" points="${points}"/>`;
    } else {
      const maxCandleW = series.length <= 12 ? 20 : 10;
      const candleWidth = Math.max(1, Math.min(maxCandleW, (plotWidth / Math.max(series.length, 1)) * 0.68));
      plot = series.map((p, i) => {
        const open = Number(p.open);
        const close = Number(p.close);
        const color = close >= open ? upColor : downColor;
        const topY = Math.min(y(open), y(close));
        const body = Math.max(1, Math.abs(y(open) - y(close)));
        return `<line class="wick" stroke="${color}" x1="${x(i)}" y1="${y(Number(p.high))}" x2="${x(i)}" y2="${y(Number(p.low))}"/><rect class="candle" x="${x(i) - candleWidth / 2}" y="${topY}" width="${candleWidth}" height="${body}" fill="${color}"/>`;
      }).join('');
      const ma = series.map((p, i) => (p.ma5 == null ? null : `${x(i)},${y(Number(p.ma5))}`)).filter(Boolean).join(' ');
      if (ma) plot += `<polyline class="ma-line" points="${ma}"/>`;
    }

    // 3. Discipline level lines
    const isFundChart = ['STRATEGY_FUND', 'STRATEGY_PORTFOLIO'].includes(payload.asset?.asset_type);
    const lvlFmt = v => `${isFundChart ? '¥' : ''}${fmtMoney(v, Math.abs(v) >= 1000 ? 2 : 3)}`;
    const levelMeta = payload.lines
      ? [
          [isFundChart ? '本金' : '成本', payload.lines.cost, resolveThemeColor('--blue', '#2463c4')],
          ['止损', payload.lines.stop_loss, resolveThemeColor('--red', '#c83144')],
          ['止盈', payload.lines.take_profit, resolveThemeColor('--amber', '#92620b')],
        ].filter(([, value]) => Number.isFinite(value))
      : [];
    const levelSvg = levelMeta
      .map(([name, value, color]) => `<line class="level" stroke="${color}" x1="${left}" y1="${y(value)}" x2="${plotRight}" y2="${y(value)}"/><text class="tag" fill="${color}" x="${left + 5}" y="${y(value) - 4}">${name} ${lvlFmt(value)}</text>`)
      .join('');

    // 4. Determine active bar (preserve hovered bar across 2s realtime polling if pointer is inside chart!)
    const preservedAbsIdx = resolvePreservedHoverIndex(chartState, windowKey, full, windowState);
    const isCursorTracking = preservedAbsIdx !== null;
    const activeAbsIndex = isCursorTracking ? preservedAbsIdx : (windowState.end - 1);
    const activeVisIndex = clamp(activeAbsIndex - windowState.start, 0, series.length - 1);
    const activePoint = full[activeAbsIndex] || series[series.length - 1];

    // 5. Vertically Aligned Point-in-Time Chip Distribution SVG (height=340, top=8, bottom=28, plotHeight=304)
    const chipBinsCount = 96;
    const chips = computeChipProfileAt(full, activeAbsIndex, min, max, chipBinsCount, activePeriod);
    const chipX = 6;
    const chipAxisWidth = isCompactSide ? 54 : 60;
    const chipAxisX = Math.max(chipX + 36, sideWidth - chipAxisWidth);
    const chipMax = Math.max(24, chipAxisX - chipX - 4);
    const chipBarHeight = Math.max(1.2, (plotHeight / chipBinsCount) * 0.86);

    // Chip axis grid uses the EXACT SAME `y(price)` formula and 8 grid ticks [8 .. 312] as #priceMainSurface!
    let chipAxisTicks = '';
    for (let i = 0; i < 8; i++) {
      const price = max - (i * (max - min)) / 7;
      const ty = y(price);
      chipAxisTicks += `<line class="chip-axis-grid" x1="${chipX}" y1="${ty}" x2="${chipAxisX}" y2="${ty}"/>` +
        `<line class="chip-axis-tick" x1="${chipAxisX - 3}" y1="${ty}" x2="${chipAxisX + 2}" y2="${ty}"/>` +
        `<text class="chip-axis-label" x="${chipAxisX + 3}" y="${ty + 3}">${fmtMoney(price, axisDigits)}</text>`;
    }

    const chipBarsSvg = renderChipBarsInnerSvg(chips, chipX, chipMax, chipBarHeight, upColor, downColor);
    const activeCloseY = y(chips.closePrice);
    const avgCostInAxis = chips.avgCost >= min && chips.avgCost <= max;
    const avgCostY = y(chips.avgCost);
    const chipPriceTagSvg = renderChipPriceTagInnerSvg(chips.closePrice, activeCloseY, sideWidth, chipAxisX, axisDigits);
    const chipFooterInner = buildChipFooterHtml(chips, isCursorTracking, upColor, downColor, pxDigits);

    const chipHtml = `<aside class="chip-side-panel kline-board-chip-panel">` +
      `<div id="chipSurfaceBox" class="chip-surface-box">` +
      `<svg id="chipProfileSvg" class="chip-profile-svg" viewBox="0 0 ${sideWidth} ${height}" preserveAspectRatio="none">` +
      `${chipAxisTicks}` +
      `<g id="chipBarsGroup" class="chip-bars-group">${chipBarsSvg}</g>` +
      `<line id="chipAvgCostLine" class="chip-avg-cost-line" x1="${chipX}" y1="${avgCostY.toFixed(2)}" x2="${chipAxisX}" y2="${avgCostY.toFixed(2)}" visibility="${avgCostInAxis ? 'visible' : 'hidden'}"/>` +
      `<line id="chipPriceCrosshair" class="chip-price-crosshair" x1="0" y1="${activeCloseY.toFixed(2)}" x2="${chipAxisX}" y2="${activeCloseY.toFixed(2)}"/>` +
      `<line class="chip-axis-line" x1="${chipAxisX}" y1="${top}" x2="${chipAxisX}" y2="${height - bottom}"/>` +
      `<line class="chip-plot-baseline" x1="${chipX}" y1="${height - bottom}" x2="${sideWidth - 4}" y2="${height - bottom}"/>` +
      `<g id="chipPriceTagGroup" class="chip-price-tag-group">${chipPriceTagSvg}</g>` +
      `<text class="chip-bottom-caption" x="${chipX}" y="${height - 8}">筹码密度 · 平均成本虚线</text>` +
      `</svg>` +
      `</div>` +
      `<div id="chipFooter" class="chip-footer kline-board-chip-footer">${chipFooterInner}</div>` +
      `</aside>`;

    // 6. X-axis labels on #priceMainSurface (inside the matching 28px bottom band, y = height - 8 = 332)
    const labelAt = i => {
      const t = String(series[i].time);
      if (activePeriod === '1y') return t.slice(0, 4) + '年';
      return t.includes('T')
        ? (activePeriod === '5d' || windowState.end - windowState.start > 260
            ? t.slice(5, 10) + ' ' + t.slice(11, 16)
            : t.slice(11, 16))
        : t.slice(0, 10);
    };
    const indices = [...new Set([0, Math.floor((series.length - 1) / 2), series.length - 1])];
    const labels = indices
      .map((i, idx) => `<text x="${idx === 0 ? left : idx === indices.length - 1 ? plotRight - 2 : x(i)}" style="text-anchor:${idx === 0 ? 'start' : idx === indices.length - 1 ? 'end' : 'middle'}" y="${height - 8}">${escHtml(labelAt(i))}</text>`)
      .join('');

    // 7. Indicators, Zoom Bar, and X-Axis Scrubber
    const indicatorScale = { width: mainWidth, height: 82, left, right, x };
    const isIntraday = activePeriod === 'time' || activePeriod === '5d' || (activePeriod.endsWith('m') && activePeriod !== '1mo');
    const lastDayMs = Date.parse(String(full[full.length - 1]?.time || '').slice(0, 10));
    const presetDefs = isIntraday
      ? [['1d', '近1日', 1], ['5d', '近5日', 5], ['1m', '近1月', 31], ['all', '全部', 0]]
      : [['1m', '近1月', 31], ['3m', '近3月', 92], ['6m', '近6月', 183], ['1y', '近1年', 366], ['all', '近3年/全部', 0]];
    const presetHtml = presetDefs.map(([key, lbl, days]) => {
      let pStart = 0;
      if (days > 0 && Number.isFinite(lastDayMs)) {
        const cutIso = new Date(lastDayMs - days * 86400000).toISOString().slice(0, 10);
        const idx = full.findIndex(item => String(item.time || '').slice(0, 10) >= cutIso);
        pStart = idx >= 0 ? Math.min(idx, full.length - minSpan) : Math.max(0, full.length - minSpan);
      }
      const isActive = Math.abs(windowState.start - pStart) <= 1 && windowState.end === full.length;
      return `<button type="button" class="chart-zoom-btn ${isActive ? 'is-active' : ''}" data-chart-horizon="${key}" data-range-start="${pStart}" data-range-end="${full.length}">${lbl}</button>`;
    }).join('');

    const zoomBarHtml = `<div class="chart-zoom-bar" data-default-span="${defaultVisible}">` +
      `<div class="chart-zoom-range"><span>可视区间</span><strong>${escHtml(formatBarTimestamp(series[0].time))} ~ ${escHtml(formatBarTimestamp(series[series.length - 1].time))}</strong><small>显示 ${series.length} / ${full.length} 根</small></div>` +
      `<div class="chart-zoom-controls" role="group" aria-label="横轴时间跨度与缩放">${presetHtml}<span class="chart-zoom-sep" aria-hidden="true"></span>` +
      `<button type="button" class="chart-zoom-btn" data-chart-zoom="in" title="放大横轴（聚焦细节）">＋ 放大</button>` +
      `<button type="button" class="chart-zoom-btn" data-chart-zoom="out" title="缩小横轴（查看更多历史）">－ 缩小</button>` +
      `<button type="button" class="chart-zoom-btn" data-chart-zoom="reset" title="重置默认横轴视野">⟲ 重置</button></div></div>`;

    const scrubH = 38;
    const scrubPadL = left;
    const scrubPadR = 8;
    const scrubW = Math.max(120, width - scrubPadL - scrubPadR);
    const sampleStep = Math.max(1, Math.ceil(full.length / 240));
    const sampled = [];
    for (let i = 0; i < full.length; i += sampleStep) sampled.push([i, Number(full[i].close)]);
    if (sampled[sampled.length - 1]?.[0] !== full.length - 1) {
      sampled.push([full.length - 1, Number(full[full.length - 1].close)]);
    }
    const sCloses = sampled.map(p => p[1]);
    const sMin = Math.min(...sCloses);
    const sMax = Math.max(...sCloses);
    const sSpan = (sMax - sMin) || 1;
    const sx = idx => scrubPadL + (full.length > 1 ? idx / (full.length - 1) : 0.5) * scrubW;
    const sy = val => 4 + ((sMax - val) * 20) / sSpan;
    const scrubPts = sampled.map(([idx, val]) => `${sx(idx).toFixed(1)},${sy(val).toFixed(1)}`).join(' ');
    const selX1 = scrubPadL + (windowState.start / Math.max(full.length, 1)) * scrubW;
    const selX2 = Math.max(selX1 + 8, scrubPadL + (windowState.end / Math.max(full.length, 1)) * scrubW);
    const midIdx = Math.floor((full.length - 1) / 2);

    const scrubberHtml = `<div class="chart-x-scrubber" data-scrub-left="${scrubPadL}" data-scrub-width="${scrubW}" data-view-width="${width}" title="拖拽选区平移横轴 · 拖动左右边缘手柄缩放时间范围">` +
      `<svg viewBox="0 0 ${width} ${scrubH}" preserveAspectRatio="none">` +
      `<rect class="scrubber-track" x="${scrubPadL}" y="2" width="${scrubW}" height="24" rx="4"/>` +
      `<polygon class="scrubber-area" points="${scrubPadL},26 ${scrubPts} ${scrubPadL + scrubW},26"/>` +
      `<polyline class="scrubber-line" points="${scrubPts}"/>` +
      `<rect class="scrubber-mask" x="${scrubPadL}" y="2" width="${Math.max(0, selX1 - scrubPadL)}" height="24"/>` +
      `<rect class="scrubber-mask" x="${selX2}" y="2" width="${Math.max(0, scrubPadL + scrubW - selX2)}" height="24"/>` +
      `<rect class="scrubber-window" data-scrub-role="move" x="${selX1}" y="2" width="${selX2 - selX1}" height="24" rx="3"/>` +
      `<rect class="scrubber-handle" data-scrub-role="left" x="${selX1 - 4}" y="5" width="8" height="18" rx="2"/>` +
      `<rect class="scrubber-handle" data-scrub-role="right" x="${selX2 - 4}" y="5" width="8" height="18" rx="2"/>` +
      `<text class="scrubber-label" x="${scrubPadL}" y="36" style="text-anchor:start">${escHtml(formatBarTimestamp(full[0].time))}</text>` +
      `<text class="scrubber-label" x="${scrubPadL + scrubW / 2}" y="36" style="text-anchor:middle">${escHtml(formatBarTimestamp(full[midIdx].time))}</text>` +
      `<text class="scrubber-label" x="${scrubPadL + scrubW}" y="36" style="text-anchor:end">${escHtml(formatBarTimestamp(full[full.length - 1].time))}</text>` +
      `</svg></div>`;

    const crossVisibility = isCursorTracking ? 'visible' : 'hidden';
    const activePx = x(activeVisIndex);
    const activePy = y(Number(activePoint.close));

    const nextChartHtml = `${zoomBarHtml}` +
      `<div id="chartHoverStats" class="chart-hover-stats"></div>` +
      `<div class="chart-body-grid kline-board-body-grid${isStackedBody ? ' is-stacked' : ''}">` +
      `<div class="chart-left-stack">` +
      `<div id="priceMainSurface" class="price-main-surface">` +
      `<svg class="kline-main-svg" viewBox="0 0 ${mainWidth} ${height}" preserveAspectRatio="none">` +
      `<defs><linearGradient id="areaFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#67d9dc" stop-opacity=".22"/><stop offset="1" stop-color="#67d9dc" stop-opacity="0"/></linearGradient></defs>` +
      `${grid}${plot}${levelSvg}${labels}` +
      `<line id="crosshairX" class="crosshair" x1="${activePx}" x2="${activePx}" y1="${top}" y2="${height - bottom}" visibility="${crossVisibility}"/>` +
      `<line id="crosshairY" class="crosshair" x1="${left}" x2="${plotRight}" y1="${activePy}" y2="${activePy}" visibility="${crossVisibility}"/>` +
      `</svg></div>` +
      `<div class="indicator-stack">` +
      `${renderIndicatorSvgFallback(series, indicatorScale, 'amount', upColor, downColor)}` +
      `${renderIndicatorSvgFallback(series, indicatorScale, 'kdj', upColor, downColor)}` +
      `${renderIndicatorSvgFallback(series, indicatorScale, 'macd', upColor, downColor)}` +
      `</div></div>` +
      `${chipHtml}` +
      `</div>${scrubberHtml}`;

    if (!prefix && chartEl._lastChartHtml === nextChartHtml) {
      chartEl._lastChartSig = chartSig;
      syncChipSurfaceAlignment(query);
      return;
    }
    chartEl._lastChartSig = chartSig;
    chartEl._lastChartHtml = nextChartHtml;
    chartEl.innerHTML = nextChartHtml;

    if (prefix && typeof chartEl.querySelectorAll === 'function') {
      chartEl.querySelectorAll('[id]').forEach(element => {
        element.id = prefix + element.id;
      });
      const area = query('#chart .area');
      if (area && area.style) area.style.fill = `url(#${prefix}areaFill)`;
    }

    if (isCursorTracking) {
      const rootNode = context?.root || chartEl;
      if (rootNode && typeof rootNode.querySelectorAll === 'function') {
        rootNode.querySelectorAll('.linked-crosshair').forEach(line => {
          line.setAttribute('x1', activePx);
          line.setAttribute('x2', activePx);
          line.setAttribute('visibility', 'visible');
        });
      }
    }

    renderHoverStatsFallback(activePoint, activeAbsIndex, payload, context);
    syncChipSurfaceAlignment(query);

    bindKlineBoardInteraction(
      payload,
      series,
      {
        width: mainWidth,
        sideWidth,
        height,
        left,
        right,
        top,
        bottom,
        plotHeight,
        plotRight,
        min,
        max,
        x,
        y,
        chipX,
        chipAxisX,
        chipMax,
        chipBarHeight,
        chipBinsCount,
        axisDigits,
        pxDigits,
        upColor,
        downColor,
        activePeriod,
        windowKey,
      },
      context
    );

    const volEl = query('#volatility');
    if (volEl) volEl.textContent = '';
    const ddEl = query('#drawdown');
    if (ddEl) ddEl.textContent = '';
    const momEl = query('#momentum');
    if (momEl) momEl.textContent = '';
    const freqEl = query('#chartFrequency');
    if (freqEl) {
      freqEl.textContent = '';
      freqEl.hidden = true;
    }
  }

  /* ===================== Live Pointer Hover, Zoom, Pan & Scrubber Interaction ===================== */

  function bindKlineBoardInteraction(payload, visible, scale, context = null) {
    const globalState = getGlobalState();
    const query = context?.query || (selector => (typeof document !== 'undefined' ? document.querySelector(selector) : null));
    const chartState = context?.state || globalState;
    const root = context?.root || (typeof document !== 'undefined' ? document : null);
    const element = query('#priceMainSurface');
    if (!element) return;

    const full = payload.series || [];
    const minSpan = Math.min(5, full.length);

    const applyPointInTimeChipDom = (absIdx, isCursorTracking) => {
      const clampedAbs = clamp(absIdx, 0, full.length - 1);
      const chips = computeChipProfileAt(
        full,
        clampedAbs,
        scale.min,
        scale.max,
        scale.chipBinsCount || 96,
        scale.activePeriod || payload.period || '1d'
      );
      const barsGroup = query('#chipBarsGroup');
      if (barsGroup) {
        barsGroup.innerHTML = renderChipBarsInnerSvg(
          chips,
          scale.chipX,
          scale.chipMax,
          scale.chipBarHeight,
          scale.upColor,
          scale.downColor
        );
      }
      const closeY = scale.y(chips.closePrice);
      const chipCross = query('#chipPriceCrosshair');
      if (chipCross) {
        chipCross.setAttribute('y1', closeY.toFixed(2));
        chipCross.setAttribute('y2', closeY.toFixed(2));
      }
      const avgLine = query('#chipAvgCostLine');
      if (avgLine) {
        const inBounds = chips.avgCost >= scale.min && chips.avgCost <= scale.max;
        const avgY = scale.y(chips.avgCost);
        avgLine.setAttribute('y1', avgY.toFixed(2));
        avgLine.setAttribute('y2', avgY.toFixed(2));
        avgLine.setAttribute('visibility', inBounds ? 'visible' : 'hidden');
      }
      const tagGroup = query('#chipPriceTagGroup');
      if (tagGroup) {
        tagGroup.innerHTML = renderChipPriceTagInnerSvg(
          chips.closePrice,
          closeY,
          scale.sideWidth,
          scale.chipAxisX,
          scale.axisDigits
        );
      }
      const footerEl = query('#chipFooter');
      if (footerEl) {
        footerEl.innerHTML = buildChipFooterHtml(
          chips,
          isCursorTracking,
          scale.upColor,
          scale.downColor,
          scale.pxDigits
        );
      }
    };

    const handleWheel = event => {
      if (event._chartHandled) return;
      event._chartHandled = true;
      event.preventDefault?.();
      const windowState = chartState.chartWindow;
      const old = windowState.end - windowState.start;
      const rect = element.getBoundingClientRect();
      const rectW = Math.max(rect.width || 300, 1);
      const dx = Number(event.deltaX || 0);
      const dy = Number(event.deltaY || 0);
      if (Math.abs(dx) > Math.abs(dy) && !event.ctrlKey) {
        const shift = Math.round((dx / rectW) * old * 1.2) || (dx > 0 ? 1 : -1);
        const ns = Math.max(0, Math.min(full.length - old, windowState.start + shift));
        if (ns !== windowState.start) {
          windowState.start = ns;
          windowState.end = ns + old;
          renderKlineBoardChart(payload, context);
        }
        return;
      }
      if (dy === 0) return;
      let next = Math.min(full.length, Math.max(minSpan, Math.round(old * (dy > 0 ? 1.16 : 0.86))));
      if (dy < 0 && next === old && old > minSpan) next = old - 1;
      if (dy > 0 && next === old && old < full.length) next = old + 1;
      const ratio = Math.max(0, Math.min(1, ((event.clientX - rect.left) / rectW) * (scale.width / Math.max(scale.plotRight, 1))));
      const anchor = windowState.start + Math.round(old * ratio);
      windowState.start = Math.max(0, Math.min(full.length - next, anchor - Math.round(next * ratio)));
      windowState.end = windowState.start + next;
      renderKlineBoardChart(payload, context);
    };

    const handlePointerDown = event => {
      if (event.button !== 0 || event._chartHandled) return;
      event._chartHandled = true;
      event.preventDefault?.();
      const windowState = chartState.chartWindow;
      globalState.chartDrag = {
        mode: 'pan',
        payload,
        context,
        chartState,
        startX: event.clientX,
        start: windowState.start,
        end: windowState.end,
        span: windowState.end - windowState.start,
        pixels: Math.max(element.getBoundingClientRect().width || 300, 1),
        pendingX: event.clientX,
        frame: null,
      };
      if (typeof document !== 'undefined') document.body?.classList?.add('chart-dragging');
      element.classList?.add('dragging');
    };

    const leftStack = root && typeof root.querySelector === 'function' ? root.querySelector('.chart-left-stack') : null;

    const revertToLatestVisibleBar = () => {
      if (globalState.chartDrag) return;
      chartState._klineHover = null;
      if (root && typeof root.querySelectorAll === 'function') {
        root.querySelectorAll('.crosshair').forEach(line => line.setAttribute('visibility', 'hidden'));
      }
      const crossX = query('#crosshairX');
      const crossY = query('#crosshairY');
      if (crossX) crossX.setAttribute('visibility', 'hidden');
      if (crossY) crossY.setAttribute('visibility', 'hidden');

      const windowState = chartState.chartWindow;
      const lastAbs = Math.max(0, Math.min(full.length - 1, (windowState?.end || full.length) - 1));
      const lastPoint = full[lastAbs];
      if (lastPoint) {
        renderHoverStatsFallback(lastPoint, lastAbs, payload, context);
        applyPointInTimeChipDom(lastAbs, false);
      }
    };

    const handlePointerLeave = event => {
      if (leftStack && event?.relatedTarget && typeof leftStack.contains === 'function' && leftStack.contains(event.relatedTarget)) {
        return;
      }
      revertToLatestVisibleBar();
    };

    const handlePointerMove = event => {
      if (globalState.chartDrag || event._chartMoveHandled) return;
      event._chartMoveHandled = true;
      const windowState = chartState.chartWindow;
      const rect = element.getBoundingClientRect();
      const svgX = ((event.clientX - rect.left) / Math.max(rect.width || 300, 1)) * scale.width;
      if (svgX < scale.left || svgX > scale.plotRight) return;

      const index = Math.max(
        0,
        Math.min(
          visible.length - 1,
          Math.floor(((svgX - scale.left) / Math.max(scale.plotRight - scale.left, 1)) * visible.length)
        )
      );
      const point = visible[index];
      if (!point) return;
      const absIndex = windowState.start + index;
      const px = scale.x(index);
      const py = scale.y(Number(point.close));

      const prevAbs = chartState._klineHover?.active ? chartState._klineHover.absIndex : -1;
      chartState._klineHover = {
        active: true,
        key: scale.windowKey,
        absIndex,
        time: String(point.time || ''),
      };

      const crossX = query('#crosshairX');
      const crossY = query('#crosshairY');
      if (crossX) {
        crossX.setAttribute('x1', px);
        crossX.setAttribute('x2', px);
        crossX.setAttribute('visibility', 'visible');
      }
      if (crossY) {
        crossY.setAttribute('y1', py);
        crossY.setAttribute('y2', py);
        crossY.setAttribute('visibility', 'visible');
      }
      if (root && typeof root.querySelectorAll === 'function') {
        root.querySelectorAll('.linked-crosshair').forEach(line => {
          line.setAttribute('x1', px);
          line.setAttribute('x2', px);
          line.setAttribute('visibility', 'visible');
        });
      }

      if (prevAbs !== absIndex) {
        renderHoverStatsFallback(point, absIndex, payload, context);
        applyPointInTimeChipDom(absIndex, true);
      }
    };

    const handleDblClick = event => {
      if (event && event._chartHandled) return;
      if (event) event._chartHandled = true;
      const windowState = chartState.chartWindow;
      const zBar = root && typeof root.querySelector === 'function' ? root.querySelector('.chart-zoom-bar') : null;
      const defSpan = Math.min(full.length, Math.max(minSpan, Number(zBar?.dataset?.defaultSpan) || 90));
      if (windowState.start === 0 && windowState.end === full.length) {
        windowState.start = Math.max(0, full.length - defSpan);
        windowState.end = full.length;
      } else {
        windowState.start = 0;
        windowState.end = full.length;
      }
      renderKlineBoardChart(payload, context);
    };

    element.onwheel = handleWheel;
    element.onpointerdown = handlePointerDown;
    element.onpointerleave = handlePointerLeave;
    element.onpointermove = handlePointerMove;
    element.ondblclick = handleDblClick;

    if (leftStack) {
      leftStack.onwheel = handleWheel;
      leftStack.onpointerdown = handlePointerDown;
      leftStack.onpointerleave = () => revertToLatestVisibleBar();
      leftStack.onpointermove = handlePointerMove;
      leftStack.ondblclick = handleDblClick;
    }

    if (root && typeof root.querySelectorAll === 'function') {
      root.querySelectorAll('[data-chart-horizon]').forEach(btn => {
        btn.onclick = () => {
          const windowState = chartState.chartWindow;
          const s = Math.max(0, Math.min(full.length - minSpan, Number(btn.dataset.rangeStart) || 0));
          const e = Math.min(full.length, Math.max(s + minSpan, Number(btn.dataset.rangeEnd) || full.length));
          windowState.start = s;
          windowState.end = e;
          renderKlineBoardChart(payload, context);
        };
      });
      root.querySelectorAll('[data-chart-zoom]').forEach(btn => {
        btn.onclick = () => {
          const windowState = chartState.chartWindow;
          const act = btn.dataset.chartZoom;
          const old = windowState.end - windowState.start;
          if (act === 'reset') {
            const zBar = typeof root.querySelector === 'function' ? root.querySelector('.chart-zoom-bar') : null;
            const defSpan = Math.min(full.length, Math.max(minSpan, Number(zBar?.dataset?.defaultSpan) || 90));
            windowState.start = Math.max(0, full.length - defSpan);
            windowState.end = full.length;
          } else {
            let next = Math.min(full.length, Math.max(minSpan, Math.round(old * (act === 'in' ? 0.72 : 1.38))));
            if (act === 'in' && next === old && old > minSpan) next = old - 1;
            if (act === 'out' && next === old && old < full.length) next = old + 1;
            const anchor = windowState.end;
            windowState.end = anchor;
            windowState.start = Math.max(0, windowState.end - next);
            windowState.end = Math.min(full.length, windowState.start + next);
          }
          renderKlineBoardChart(payload, context);
        };
      });
    }

    const scrubber = root && typeof root.querySelector === 'function' ? root.querySelector('.chart-x-scrubber') : null;
    if (scrubber) {
      scrubber.onpointerdown = event => {
        if (event.button !== 0) return;
        event.preventDefault?.();
        const windowState = chartState.chartWindow;
        const rect = scrubber.getBoundingClientRect();
        const viewW = Number(scrubber.dataset.viewWidth) || rect.width || 1000;
        const padL = Number(scrubber.dataset.scrubLeft) || 58;
        const scrubW = Math.max(1, Number(scrubber.dataset.scrubWidth) || (viewW - padL - 8));
        const pxScale = rect.width / viewW;
        const trackPx = Math.max(1, scrubW * pxScale);
        const trackLeft = rect.left + padL * pxScale;
        const role = event.target?.getAttribute?.('data-scrub-role') || 'track';
        if (role === 'track') {
          const clickRatio = Math.max(0, Math.min(1, (event.clientX - trackLeft) / trackPx));
          const span = windowState.end - windowState.start;
          const nextStart = Math.max(0, Math.min(full.length - span, Math.round(clickRatio * full.length - span / 2)));
          windowState.start = nextStart;
          windowState.end = nextStart + span;
          renderKlineBoardChart(payload, context);
        }
        globalState.chartDrag = {
          mode: role === 'left' ? 'scrub-left' : role === 'right' ? 'scrub-right' : 'scrub-move',
          payload,
          context,
          chartState,
          startX: event.clientX,
          start: windowState.start,
          end: windowState.end,
          span: windowState.end - windowState.start,
          pixels: trackPx,
          minSpan,
          pendingX: event.clientX,
          frame: null,
        };
        if (typeof document !== 'undefined') document.body?.classList?.add('chart-dragging');
      };
    }
  }

  /* ===================== Market Board Tile Click Enhancement & 404 Yield Fallback ===================== */

  function bindOverviewMarketTapeEnhancements() {
    if (typeof document === 'undefined' || typeof window === 'undefined') return;
    if (document._rooftopKlineBoardBound) return;
    document._rooftopKlineBoardBound = true;

    // Allow clicking treasury yield tiles on #marketTape in addition to index/crypto tiles
    document.addEventListener('click', event => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const yieldTile = event.target?.closest?.('#marketTape .market-tile.yield-tile[data-symbol]');
      if (!yieldTile) return;
      const sym = String(yieldTile.getAttribute('data-symbol') || '').trim();
      if (!sym) return;
      event.preventDefault();
      window.navigateWorkspace?.('marketquote', { asset: sym, period: '1d' });
    });

    // Transparent 404 fallback on /api/assets/<sym>/chart -> /api/kline-board?symbol=<sym>&period=<p>
    // so bond yield tiles & aliases resolve seamlessly in #marketquoteView and #overviewView
    if (typeof window.fetch === 'function' && !window.fetch._klineBoardWrapped) {
      const baseFetch = window.fetch.bind(window);
      const wrappedFetch = async (input, init) => {
        const res = await baseFetch(input, init);
        if (res.status !== 404) return res;
        const rawUrl = typeof input === 'string' ? input : (input && typeof input.url === 'string' ? input.url : '');
        const match = rawUrl.match(/\/api\/assets\/([^/?]+)\/chart(?:\?([^#]*))?$/);
        if (!match) return res;
        try {
          const sym = decodeURIComponent(match[1]);
          const params = new URLSearchParams(match[2] || '');
          const period = params.get('period') || '1d';
          const fallbackUrl = `/api/kline-board?symbol=${encodeURIComponent(sym)}&period=${encodeURIComponent(period)}&bars=1500`;
          const fbRes = await baseFetch(fallbackUrl);
          if (!fbRes.ok) return res;
          const boardData = await fbRes.json();
          if (!boardData || !boardData.ok || !Array.isArray(boardData.series)) return res;
          const adapted = {
            asset: boardData.asset || { symbol: boardData.symbol, name: boardData.name },
            quote: boardData.quote || null,
            lines: boardData.lines || null,
            periods: boardData.periods,
            period: boardData.period,
            period_label: boardData.period_label,
            chart_type: boardData.chart_type || 'candlestick',
            series: boardData.series,
            supports_ma5: (boardData.chart_type || 'candlestick') === 'candlestick',
            coverage: boardData.coverage || null,
          };
          return new Response(JSON.stringify(adapted), {
            status: 200,
            headers: { 'Content-Type': 'application/json; charset=utf-8' },
          });
        } catch (_) {
          return res;
        }
      };
      wrappedFetch._klineBoardWrapped = true;
      window.fetch = wrappedFetch;
    }
  }

  /* ===================== Global Exports & Clean Override of window.renderChart ===================== */

  const api = {
    Y_AXIS_GEOMETRY,
    priceToY,
    computeVisibleYAxis,
    computeChipProfileAt,
    buildChipFooterHtml,
    syncChipSurfaceAlignment,
    renderChart: renderKlineBoardChart,
    bindChartInteraction: bindKlineBoardInteraction,
  };

  if (typeof globalThis !== 'undefined') {
    globalThis.RoofTopKlineBoard = api;
    globalThis.renderChart = renderKlineBoardChart;
    globalThis.bindChartInteraction = bindKlineBoardInteraction;
  }
  if (typeof window !== 'undefined') {
    window.RoofTopKlineBoard = api;
    window.renderChart = renderKlineBoardChart;
    window.bindChartInteraction = bindKlineBoardInteraction;
    bindOverviewMarketTapeEnhancements();

    // Re-render any chart already mounted before defer completion
    const curState = getGlobalState();
    if (curState?.chart && typeof document !== 'undefined' && document.querySelector('#overviewView.active #chart')) {
      renderKlineBoardChart(curState.chart);
    }
    if (typeof marketQuoteState !== 'undefined' && marketQuoteState?.chart && typeof document !== 'undefined' && document.querySelector('#marketquoteView.active #mq_chart')) {
      const ctx = typeof marketQuoteChartContext === 'function' ? marketQuoteChartContext(document.querySelector('#marketquoteView')) : null;
      if (ctx) renderKlineBoardChart(marketQuoteState.chart, ctx);
    }
  }
})();
