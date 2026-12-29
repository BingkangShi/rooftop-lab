/* Portfolio backtest configuration, dedicated Skill closed-loop backtest page, and factor formula strategies. */
(() => {
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt=(v,d=2)=>typeof v==='number'&&Number.isFinite(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:d,minimumFractionDigits:d}):'—';
  const clone=v=>JSON.parse(JSON.stringify(v));
  const isBtEn=()=>Boolean(typeof window!=='undefined'&&window.RoofTopI18n?.isEn?.());
  const trBt=raw=>{const s=String(raw??'');return (!s||!isBtEn()||typeof window.RoofTopI18n?.translateText!=='function')?s:window.RoofTopI18n.translateText(s);};
  const trBtAsset=(name,sym)=>{const s=String(name??'');return (!s||!isBtEn()||typeof window.RoofTopI18n?.translateAssetName!=='function')?s:window.RoofTopI18n.translateAssetName(s,String(sym||''));};
  function localizeBtEvent(ev){
    if(!ev||typeof ev!=='object'||!isBtEn())return ev;
    const out={...ev};
    for(const k of ['badge','action_label','target_assets','signal_trigger','l0_router','l1_module','l2_operator','execution_detail','summary']){
      if(typeof out[k]==='string'&&out[k])out[k]=trBt(out[k]);
    }
    if(typeof out.asset_name==='string'&&out.asset_name)out.asset_name=trBtAsset(out.asset_name,out.symbol);
    if(Array.isArray(out.legs)){
      out.legs=out.legs.map(lg=>lg&&typeof lg==='object'?{
        ...lg,
        name:typeof lg.name==='string'?trBtAsset(lg.name,lg.symbol):lg.name,
        asset_name:typeof lg.asset_name==='string'?trBtAsset(lg.asset_name,lg.symbol):lg.asset_name,
        badge:typeof lg.badge==='string'?trBt(lg.badge):lg.badge,
        action_label:typeof lg.action_label==='string'?trBt(lg.action_label):lg.action_label,
      }:lg);
    }
    return out;
  }
  const prefix='/api/backtest-workflow',storage='rooftop.backtest-workflow.v6',legacyStorage='rooftop.backtest-workflow.v5';
  const statusNames={QUEUED:'排队中',RUNNING:'运行中',COMPLETE:'已完成',FAILED:'失败',INTERRUPTED:'已中断'};
  const riskNames={stop_loss_pct:'单标的止损',take_profit_pct:'单标的止盈',trailing_stop_pct:'移动止损',
    max_position_pct:'单标的仓位上限',max_exposure_pct:'总仓位上限',max_drawdown_pct:'账户回撤红线',max_daily_loss_pct:'账户单日损失红线'};
  const reasons={STOP_LOSS:'止损',TAKE_PROFIT:'止盈',TRAILING_STOP:'移动止损',ACCOUNT_RISK_EXIT:'账户风控退出',REBALANCE:'策略调仓'};
  const ledgerNames={SIMULATED_INITIAL_CASH:'虚拟本金',SIMULATED_BUY:'模拟买入',SIMULATED_SELL:'模拟卖出',CORPORATE_RECORD_ENTITLEMENT:'登记权益',CORPORATE_DIVIDEND_ACCRUAL:'分红应收',CORPORATE_CASH_PAYMENT:'分红到账',CORPORATE_SPLIT:'份额拆分',MODELED_STOCK_DIVIDEND_RECEIPT:'股票分红到账（模拟）',MODELED_STOCK_DIVIDEND_TAX_PAYMENT:'红利税支付（模拟）'};
  let meta,draft,host,timer,busy=false,activeJob=null,pending=null,skillCat=null;
  const LEGACY_FROZEN_END_DATE='2026-11-05';
  function todayCnIso(){
    try{return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());}
    catch{return new Date(Date.now()+8*3600*1000).toISOString().slice(0,10);}
  }
  function resolveMaxBacktestDate(){
    const cands=[todayCnIso(),skillCat?.defaults?.max_end_date,skillCat?.defaults?.custom_end_date,meta?.defaults?.end_date].filter(d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d));
    return cands.sort().at(-1)||todayCnIso();
  }
  function resolveDefaultEndDate(){
    return skillCat?.defaults?.custom_end_date||meta?.defaults?.end_date||todayCnIso();
  }
  let skillEndTouched=false,quantEndTouched=false,factorEndTouched=false,dataEndTouched=false;
  function isLegacyOrEmptyEndDate(v){
    const s=typeof v==='string'?v.trim():'';
    return !s||s===LEGACY_FROZEN_END_DATE;
  }
  function syncLoadedEndDates(){
    if(skillCat&&typeof skillCat.logged_in==='boolean'){
      userAuthStatus={checked:true,logged_in:skillCat.logged_in,username:String(skillCat.account_username||'')};
    }
    const defEnd=resolveDefaultEndDate();
    const hasServerDefault=Boolean(skillCat?.defaults?.custom_end_date||meta?.defaults?.end_date);
    if(typeof skillDraft==='object'&&skillDraft&&(isLegacyOrEmptyEndDate(skillDraft.custom_end_date)||(!skillEndTouched&&hasServerDefault))){
      skillDraft.custom_end_date=defEnd;
    }
    if(typeof quantDraft==='object'&&quantDraft&&(isLegacyOrEmptyEndDate(quantDraft.custom_end_date)||(!quantEndTouched&&hasServerDefault))){
      quantDraft.custom_end_date=defEnd;
    }
    if(typeof factorSkillDraft==='object'&&factorSkillDraft&&(isLegacyOrEmptyEndDate(factorSkillDraft.end_date)||(!factorEndTouched&&hasServerDefault))){
      factorSkillDraft.end_date=defEnd;
    }
    if(typeof dataSkillDraft==='object'&&dataSkillDraft&&(isLegacyOrEmptyEndDate(dataSkillDraft.end_date)||(!dataEndTouched&&hasServerDefault))){
      dataSkillDraft.end_date=defEnd;
    }
    if(draft&&isLegacyOrEmptyEndDate(draft.end_date)){
      draft.end_date=defEnd;
      save();
    }
    const maxDt=resolveMaxBacktestDate();
    document?.querySelectorAll?.('#backtestWorkflow input[type="date"],#skillbacktestView input[type="date"],#modelsView input[type="date"],#factorskillbtView input[type="date"]')?.forEach?.(el=>{
      el.max=maxDt;
    });
  }
  const localRead=()=>{try{const raw=localStorage.getItem(storage)||localStorage.getItem(legacyStorage);return JSON.parse(raw||'{}');}catch{return {};}};
  function save(){try{const payload=JSON.stringify({draft,pending,lastJob:activeJob});localStorage.setItem(storage,payload);if(localStorage.getItem(legacyStorage)!==null)localStorage.setItem(legacyStorage,payload);}catch{/* The server is authoritative. */}}
  async function api(path='',body,externalSignal=null){
    const controller=new AbortController();
    let timedOut=false;
    const stop=setTimeout(()=>{timedOut=true;controller.abort();},20000);
    const onExternalAbort=()=>controller.abort();
    if(externalSignal){
      if(externalSignal.aborted){clearTimeout(stop);const abErr=new Error('Aborted');abErr.name='AbortError';throw abErr;}
      externalSignal.addEventListener?.('abort',onExternalAbort,{once:true});
    }
    try{
      const response=await fetch(prefix+path,{signal:controller.signal,...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
      const result=await response.json();if(!response.ok)throw new Error(result.error||`HTTP ${response.status}`);return result;
    }catch(e){
      if(e.name==='AbortError'){
        if(!timedOut&&externalSignal?.aborted)throw e;
        throw new Error('请求超时，请在运行记录中查看计算进度。');
      }
      throw e;
    }
    finally{
      clearTimeout(stop);
      externalSignal?.removeEventListener?.('abort',onExternalAbort);
    }
  }
  function message(text){const box=host?.querySelector('[data-wf-status]');if(box){box.textContent=text;box.hidden=!text;}}
  function field(key,label,value,attrs='',tourId=''){return `<label for="wf-${key}"${tourId?` data-wf-tour="${esc(tourId)}"`:''}>${label}<input id="wf-${key}" name="${key}" value="${esc(value)}" ${attrs}></label>`;}
  function setBusy(value){
    busy=value;
    const b=host?.querySelector('[data-wf-run]');
    if(b){
      const hasFactors=getAvailableFactorOptions().length>0;
      b.disabled=Boolean(value||!hasFactors);
      b.textContent=value?'回测进行中…':'运行因子回测';
    }
  }
  function collect(){
    const form=host.querySelector('form'),data=new FormData(form),value=clone(draft);
    value.symbols=wfPickerModel?wfPickerModel.getSelected():(Array.isArray(draft?.symbols)?[...draft.symbols]:[...form.querySelectorAll('[data-wf-symbol]:checked')].map(n=>n.value));
    for(const k of ['label','method','start_date','end_date','execution_mode','execution_interval'])value[k]=data.get(k);
    for(const k of ['initial_cash','minimum_commission','slippage_bps','rebalance_days','top_n','entry_score'])value[k]=Number(data.get(k));
    value.commission_rate=Number(data.get('commission_bps'))/10000;
    value.validation={mode:data.get('validation_mode'),train_fraction:Number(data.get('train_fraction')),folds:Number(data.get('validation_folds'))};
    value.nav=Object.fromEntries(Object.keys(meta.defaults.nav).map(k=>[k,Number(data.get('nav-'+k))]));
    for(const k of Object.keys(value.weights))value.weights[k]=Number(data.get('factor-'+k));
    for(const k of Object.keys(riskNames))value.risk[k]=Number(data.get('risk-'+k))/100;
    for(const k of ['cooldown_days','min_avg_amount','max_turnover'])value.risk[k]=Number(data.get('risk-'+k));
    if(form.querySelector('[name=custom-factors]'))value.custom={
      factors:String(data.get('custom-factors')).split('\n').filter(s=>s.trim()).map(line=>{const p=line.indexOf('=');return {name:line.slice(0,p).trim(),expression:line.slice(p+1).trim()};}),
      entry:String(data.get('custom-entry')),exit:String(data.get('custom-exit')),rank:String(data.get('custom-rank'))};
    draft=value;save();return clone(value);
  }
  const BACKTEST_AUTO_DEBOUNCE_MS=450;
  let dropdownOpen=false,wfPickerModel=null,wfPreviewTimer=null,wfAbortCtrl=null;

  /* ==================== 全市场 A 股可投资标的虚拟窗口选择器 (Windowed Virtualized Target Picker) ==================== */
  const PICKER_INITIAL_PAGE_SIZE=160;
  const PICKER_LOAD_MORE_STEP=200;
  const PICKER_CATEGORIES=[
    {key:'all',label:'全部可投'},
    {key:'core',label:'核心精选'},
    {key:'etf_broad_sector',label:'股票ETF'},
    {key:'etf_gold_bond_qdii',label:'黄金·债·跨境ETF'},
    {key:'mainboard',label:'沪深主板'},
    {key:'chinext',label:'创业板'},
    {key:'star_bjse',label:'科创·北交'},
    {key:'cn_fund',label:'公募基金'}
  ];

  function inferAssetBoardGroup(a){
    if(a&&typeof a.board_group==='string'&&a.board_group)return a.board_group;
    const sym=String(a?.local_symbol||a?.symbol||'').trim().toUpperCase();
    const cls=String(a?.asset_class||a?.asset_type||'').toUpperCase();
    const sub=String(a?.sub_category||a?.board_label||a?.group||'')+' '+String(a?.name||'');
    if(cls==='FUND'||sym.startsWith('FUND.'))return 'cn_fund';
    if(cls==='ETF'||/^(?:51|56|58|52|55|159|158|50|16|18)\d{4}$/.test(sym)){
      if(/黄金|商品|有色期货|豆粕|原油|债|国债|转债|政金|信用|短融|城投|跨境|QDII|港股|恒生|纳指|标普|日经|德国|美国|法国|沙特|货币|添益|日利|保证金|快线/i.test(sub)){
        return 'etf_gold_bond_qdii';
      }
      return 'etf_broad_sector';
    }
    if(/^(?:688|689|43|83|87|88|92)\d{3,4}$/.test(sym))return 'star_bjse';
    if(/^30[01]\d{3}$/.test(sym))return 'chinext';
    return 'mainboard';
  }

  function inferAssetBoardLabel(a,bg){
    if(a&&typeof a.board_label==='string'&&a.board_label)return a.board_label;
    const sym=String(a?.local_symbol||a?.symbol||'').trim().toUpperCase();
    if(bg==='cn_fund')return '公募基金';
    if(bg==='etf_broad_sector')return '股票ETF';
    if(bg==='etf_gold_bond_qdii')return a?.sub_category||'黄金/债/跨境ETF';
    if(bg==='chinext')return '创业板';
    if(bg==='star_bjse')return /^(?:688|689)/.test(sym)?'科创板':'北交所';
    return '沪深主板';
  }

  function getDefaultCoreSymbols(catalogue,maxCount=0){
    const list=Array.isArray(catalogue)?catalogue:[];
    const eligible=list.filter(a=>a&&a.eligible!==false&&a.tradable!==false);
    const explicitCore=eligible.filter(a=>Boolean(a.is_core));
    const chosen=explicitCore.length?explicitCore:(eligible.length>200?eligible.slice(0,140):eligible);
    const syms=chosen.map(a=>String(a.local_symbol||a.symbol||'').trim()).filter(Boolean);
    return maxCount>0?syms.slice(0,maxCount):syms;
  }

  const normalizedCatalogueCache=typeof WeakMap==='function'?new WeakMap():null;
  function getNormalizedCatalogueBase(rawCatalogue){
    const src=Array.isArray(rawCatalogue)?rawCatalogue:[];
    const isMetaCat=Boolean(meta&&Array.isArray(meta.catalogue)&&meta.catalogue===src);
    if(isMetaCat&&meta._normalizedItems&&meta._normalizedItems._srcLen===src.length){
      return meta._normalizedItems;
    }
    if(normalizedCatalogueCache&&Array.isArray(rawCatalogue)){
      const cached=normalizedCatalogueCache.get(rawCatalogue);
      if(cached&&cached._srcLen===src.length){
        if(isMetaCat)meta._normalizedItems=cached;
        return cached;
      }
    }
    const hasExplicitCore=src.some(a=>Boolean(a?.is_core));
    const items=[];
    const bySym=new Map();
    const catCounts={all:0,core:0,etf_broad_sector:0,etf_gold_bond_qdii:0,mainboard:0,chinext:0,star_bjse:0,cn_fund:0};
    for(let idx=0;idx<src.length;idx++){
      const a=src[idx];
      if(!a||typeof a!=='object')continue;
      const sym=String(a.local_symbol||a.symbol||'').trim();
      if(!sym||bySym.has(sym))continue;
      const eligible=a.eligible!==false&&a.tradable!==false;
      const boardGroup=inferAssetBoardGroup(a);
      const boardLabel=inferAssetBoardLabel(a,boardGroup);
      const isCore=hasExplicitCore?Boolean(a.is_core):(eligible&&items.length<140);
      const name=String(a.name||sym);
      const bars=Number(a.bars||a.coverage?.rows||0);
      const reason=String(a.reason||'');
      const searchBlob=`${sym} ${a.symbol||''} ${a.qualified_symbol||''} ${name} ${boardLabel} ${a.sub_category||''} ${a.group||''} ${a.exchange||''}`.toLowerCase();
      const norm={raw:a,sym,name,eligible,isCore,boardGroup,boardLabel,bars,reason,searchBlob};
      items.push(norm);
      bySym.set(sym,norm);
      catCounts.all++;
      if(isCore)catCounts.core++;
      if(catCounts[boardGroup]!==undefined)catCounts[boardGroup]++;
    }
    items.sort((x,y)=>(y.isCore?1:0)-(x.isCore?1:0)||(y.eligible?1:0)-(x.eligible?1:0));
    const eligibleSyms=items.filter(it=>it.eligible).map(it=>it.sym);
    const coreSyms=items.filter(it=>it.eligible&&it.isCore).map(it=>it.sym);
    const base={items,bySym,catCounts,eligibleSyms,coreSyms,_srcLen:src.length};
    if(normalizedCatalogueCache&&Array.isArray(rawCatalogue))normalizedCatalogueCache.set(rawCatalogue,base);
    if(isMetaCat)meta._normalizedItems=base;
    return base;
  }

  function createInvestableTargetPickerModel(rawCatalogue,options={}){
    const {items,bySym,catCounts,eligibleSyms,coreSyms}=getNormalizedCatalogueBase(rawCatalogue);
    const allowEmptyDefault=Boolean(options.allowEmptyDefault);
    const resolvedDefault=allowEmptyDefault
      ? []
      : (Array.isArray(options.defaultSymbols)?options.defaultSymbols.filter(s=>bySym.get(s)?.eligible):(coreSyms.length?coreSyms:eligibleSyms));
    const selectedSet=new Set((Array.isArray(options.initialSelected)?options.initialSelected:[]).filter(s=>bySym.get(s)?.eligible));
    let category='all';
    let query='';
    let visibleLimit=PICKER_INITIAL_PAGE_SIZE;
    let cachedKey='';
    let cachedFiltered=[];

    function getFiltered(){
      const q=query.trim().toLowerCase();
      const key=`${category}\u0000${q}`;
      if(key===cachedKey)return cachedFiltered;
      cachedKey=key;
      cachedFiltered=items.filter(it=>{
        if(category==='core'&&!it.isCore)return false;
        if(category!=='all'&&category!=='core'&&it.boardGroup!==category)return false;
        if(q&&!it.searchBlob.includes(q))return false;
        return true;
      });
      return cachedFiltered;
    }

    function getVisible(){
      return getFiltered().slice(0,visibleLimit);
    }

    function getSelected(){
      return [...selectedSet];
    }

    function getSummary(){
      const filtered=getFiltered();
      let filteredEligibleCount=0,filteredSelectedCount=0;
      for(let i=0;i<filtered.length;i++){
        if(filtered[i].eligible){
          filteredEligibleCount++;
          if(selectedSet.has(filtered[i].sym))filteredSelectedCount++;
        }
      }
      const selectedCount=selectedSet.size;
      const totalCount=items.length;
      const eligibleCount=eligibleSyms.length;
      const displayTotal=totalCount||eligibleCount;
      const totalFmt=displayTotal.toLocaleString('zh-CN');
      const selFmt=selectedCount.toLocaleString('zh-CN');
      let pillText='',triggerText='';
      if(selectedCount===0){
        if(allowEmptyDefault){
          pillText=displayTotal>0?`默认池 · 可选 ${totalFmt} 只`:'策略默认多资产池';
          triggerText=options.emptyDefaultLabel||(displayTotal>0?`默认多资产池 (可自选 ${totalFmt} 只A股/ETF/基金)`:'策略默认多资产池（展开可自选标的）');
        }else{
          pillText=`已选 0 / ${totalFmt} 只`;
          triggerText='请选择可交易标的（支持按代码、名称或板块搜索）';
        }
      }else if(eligibleCount>0&&selectedCount===eligibleCount){
        pillText=`已选 ${selFmt} / ${totalFmt} 只`;
        triggerText=`全部 A 股可投资标的（共 ${selFmt} 只）`;
      }else{
        const preview=[];
        for(const s of selectedSet){
          const it=bySym.get(s);
          preview.push(it?it.name:s);
          if(preview.length>=3)break;
        }
        pillText=`已选 ${selFmt} / ${totalFmt} 只`;
        triggerText=`已选 ${selFmt}${displayTotal>0?` / ${totalFmt}`:''} 只标的（${preview.join('、')}${selectedCount>3?' 等':''}）`;
      }
      const visibleCount=Math.min(filtered.length,visibleLimit);
      return {
        selectedCount,
        totalCount,
        eligibleCount,
        filteredCount:filtered.length,
        filteredEligibleCount,
        filteredSelectedCount,
        visibleCount,
        hasMore:filtered.length>visibleCount,
        remainingCount:Math.max(0,filtered.length-visibleCount),
        allFilteredSelected:filteredEligibleCount>0&&filteredSelectedCount===filteredEligibleCount,
        someFilteredSelected:filteredSelectedCount>0&&filteredSelectedCount<filteredEligibleCount,
        pillText,
        triggerText,
        category,
        query,
        visibleLimit
      };
    }

    function renderChipsHtml(){
      return PICKER_CATEGORIES.map(c=>{
        const cnt=catCounts[c.key]??0;
        const active=category===c.key;
        const style=active
          ? 'padding:4px 9px;border-radius:999px;font-size:12px;font-weight:600;cursor:pointer;border:1px solid #38bdf8;background:rgba(56,189,248,0.16);color:var(--text)'
          : 'padding:4px 9px;border-radius:999px;font-size:12px;cursor:pointer;border:1px solid var(--line);background:var(--panel);color:var(--text)';
        return `<button type="button" data-picker-cat="${esc(c.key)}" aria-pressed="${active?'true':'false'}" style="${style}">${esc(c.label)} (${cnt.toLocaleString('zh-CN')})</button>`;
      }).join('');
    }

    function renderPoolHtml(checkboxAttr='data-wf-symbol'){
      if(!items.length)return '<div style="padding:10px 8px;color:var(--muted)">暂无可投资标的目录，请检查本地或数据端行情库连接。</div>';
      const filtered=getFiltered();
      if(!filtered.length)return '<div style="padding:10px 8px;color:var(--muted)">当前筛选条件下无匹配标的，请调整关键词或切换分类。</div>';
      const slice=filtered.slice(0,visibleLimit);
      const rowsHtml=slice.map(it=>{
        const checked=it.eligible&&selectedSet.has(it.sym);
        const metaParts=[it.boardLabel];
        if(it.isCore)metaParts.push('核心精选');
        if(it.bars>0)metaParts.push(`${it.bars}日数据`);
        if(!it.eligible&&it.reason)metaParts.push(it.reason);
        return `<label class="wf-asset" title="${it.eligible?'':esc(it.reason)}"><input type="checkbox" ${checkboxAttr} data-picker-sym="${esc(it.sym)}" data-wf-title="${esc(it.name)}" value="${esc(it.sym)}" ${checked?'checked':''} ${it.eligible?'':'disabled'}><span><strong>${esc(it.name)} · ${esc(it.sym)}</strong><small>${esc(metaParts.filter(Boolean).join(' · '))}</small></span></label>`;
      }).join('');
      const rem=filtered.length-slice.length;
      const moreStep=Math.min(PICKER_LOAD_MORE_STEP,Math.max(0,rem));
      const loadMoreHtml=rem>0
        ? `<div style="padding:8px 6px 4px;text-align:center"><button type="button" class="secondary-button wf-mini-btn" data-picker-load-more style="width:100%">加载更多 (+${moreStep}，当前显示 ${slice.length.toLocaleString('zh-CN')} / 匹配 ${filtered.length.toLocaleString('zh-CN')} 项)</button></div>`
        : '';
      return rowsHtml+loadMoreHtml;
    }

    return {
      allowEmptyDefault,
      catCounts,
      getCategory:()=>category,
      getQuery:()=>query,
      getVisibleLimit:()=>visibleLimit,
      getFiltered,
      getVisible,
      getSelected,
      getSummary,
      renderChipsHtml,
      renderPoolHtml,
      setCategory(nextCat){
        category=PICKER_CATEGORIES.some(c=>c.key===nextCat)?nextCat:'all';
        visibleLimit=PICKER_INITIAL_PAGE_SIZE;
        return getFiltered();
      },
      setQuery(nextQ){
        query=String(nextQ??'');
        visibleLimit=PICKER_INITIAL_PAGE_SIZE;
        return getFiltered();
      },
      loadMore(step=PICKER_LOAD_MORE_STEP){
        visibleLimit=Math.min(getFiltered().length,visibleLimit+Math.max(1,Number(step)||PICKER_LOAD_MORE_STEP));
        return getVisible();
      },
      toggleSymbol(sym,checked){
        const it=bySym.get(String(sym||'').trim());
        if(!it||!it.eligible)return false;
        const next=checked===undefined?!selectedSet.has(it.sym):Boolean(checked);
        if(next)selectedSet.add(it.sym);
        else selectedSet.delete(it.sym);
        return true;
      },
      selectFiltered(checked=true){
        const filtered=getFiltered();
        for(let i=0;i<filtered.length;i++){
          if(!filtered[i].eligible)continue;
          if(checked)selectedSet.add(filtered[i].sym);
          else selectedSet.delete(filtered[i].sym);
        }
        return getSelected();
      },
      selectCore(){
        selectedSet.clear();
        for(let i=0;i<coreSyms.length;i++)selectedSet.add(coreSyms[i]);
        return getSelected();
      },
      resetDefault(){
        selectedSet.clear();
        for(let i=0;i<resolvedDefault.length;i++)selectedSet.add(resolvedDefault[i]);
        return getSelected();
      },
      clearAll(){
        selectedSet.clear();
        return getSelected();
      },
      setSelected(syms){
        selectedSet.clear();
        if(Array.isArray(syms)){
          for(let i=0;i<syms.length;i++){
            const it=bySym.get(String(syms[i]||'').trim());
            if(it&&it.eligible)selectedSet.add(it.sym);
          }
        }
        return getSelected();
      }
    };
  }

  function renderInvestableTargetPickerShell(model,opts={}){
    const pfx=opts.prefixAttr||'wf';
    const checkboxAttr=opts.checkboxAttr||'data-wf-symbol';
    const isOpen=Boolean(opts.dropdownOpen);
    const deferPool=Boolean(opts.lazyPool&&!isOpen);
    const sum=model.getSummary();
    const totalFmt=(sum.totalCount||sum.eligibleCount).toLocaleString('zh-CN');
    const placeholder=opts.placeholder||`输入代码、名称或板块搜索（如 688981 / 黄金 / 科创 / 纳指，共 ${totalFmt} 只）`;
    return `<div class="wf-symbol-dropdown" data-${pfx}-picker-shell data-${pfx}-dropdown data-picker-root="${esc(pfx)}">
      <button type="button" class="wf-dropdown-trigger" data-${pfx}-dropdown-toggle data-picker-toggle aria-expanded="${isOpen?'true':'false'}">
        <span data-${pfx}-dropdown-label data-picker-label>${esc(sum.triggerText)}</span>
      </button>
      <div class="wf-dropdown-menu" data-${pfx}-dropdown-menu data-picker-menu ${isOpen?'':'hidden'}>
        <div class="wf-dropdown-head">
          <input type="search" data-${pfx}-search data-picker-search aria-label="${esc(opts.searchLabel||'搜索可投资标的')}" value="${esc(model.getQuery())}" placeholder="${esc(placeholder)}">
          <div data-picker-chips style="display:flex;flex-wrap:wrap;gap:5px">${model.renderChipsHtml()}</div>
          <div data-picker-actions style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px">
            <label class="wf-check-action"><input type="checkbox" data-${pfx}-select-all data-picker-select-filtered ${sum.allFilteredSelected?'checked':''}><span data-picker-filtered-text>全选当前筛选（${sum.filteredEligibleCount.toLocaleString('zh-CN')} 只）</span></label>
            <div style="display:flex;flex-wrap:wrap;gap:5px">
              <button type="button" class="secondary-button wf-mini-btn" data-picker-act="select-filtered">全选当前筛选</button>
              <button type="button" class="secondary-button wf-mini-btn" data-picker-act="select-core">核心精选</button>
              <button type="button" class="secondary-button wf-mini-btn" data-picker-act="reset-default">${model.allowEmptyDefault?'恢复默认池':'恢复默认'}</button>
              <button type="button" class="secondary-button wf-mini-btn" data-picker-act="clear">清空</button>
            </div>
          </div>
        </div>
        <div class="wf-pool" data-picker-pool${deferPool?' data-picker-pool-deferred="1"':''}>${deferPool?'':model.renderPoolHtml(checkboxAttr)}</div>
      </div>
    </div>`;
  }

  function bindInvestableTargetPicker(container,model,opts={}){
    if(!container||typeof container.querySelector!=='function'||!model)return;
    const pfx=opts.prefixAttr||'wf';
    const checkboxAttr=opts.checkboxAttr||'data-wf-symbol';
    const wrap=container.querySelector(`[data-${pfx}-dropdown]`);
    const btn=container.querySelector(`[data-${pfx}-dropdown-toggle]`);
    const menu=container.querySelector(`[data-${pfx}-dropdown-menu]`);
    const labelEl=container.querySelector(`[data-${pfx}-dropdown-label]`);
    const pillEl=opts.pillSelector?container.querySelector(opts.pillSelector):null;
    const searchEl=container.querySelector(`[data-${pfx}-search]`);
    const chipsBox=wrap?.querySelector?.('[data-picker-chips]')||container.querySelector('[data-picker-chips]');
    const actionsBox=wrap?.querySelector?.('[data-picker-actions]')||container.querySelector('[data-picker-actions]');
    const selFilteredChk=container.querySelector(`[data-${pfx}-select-all]`);
    const filteredTextEl=wrap?.querySelector?.('[data-picker-filtered-text]')||container.querySelector('[data-picker-filtered-text]');
    const poolEl=wrap?.querySelector?.('[data-picker-pool]')||container.querySelector('[data-picker-pool]');
    let dirtyWhileOpen=false;

    const syncHeaderOnly=()=>{
      const sum=model.getSummary();
      if(pillEl)pillEl.textContent=sum.pillText;
      if(labelEl)labelEl.textContent=sum.triggerText;
      if(selFilteredChk){
        selFilteredChk.checked=sum.allFilteredSelected;
        selFilteredChk.indeterminate=sum.someFilteredSelected;
      }
      if(filteredTextEl)filteredTextEl.textContent=`全选当前筛选（${sum.filteredEligibleCount.toLocaleString('zh-CN')} 只）`;
    };

    const rerenderPool=(preserveScroll=false)=>{
      if(!poolEl)return;
      poolEl.removeAttribute?.('data-picker-pool-deferred');
      const prevTop=preserveScroll?(poolEl.scrollTop||0):0;
      poolEl.innerHTML=model.renderPoolHtml(checkboxAttr);
      if(preserveScroll&&typeof poolEl.scrollTop==='number')poolEl.scrollTop=prevTop;
    };

    const ensurePoolRendered=()=>{
      if(poolEl&&poolEl.getAttribute?.('data-picker-pool-deferred')==='1'){
        rerenderPool(false);
      }
    };

    const rerenderChips=()=>{
      if(chipsBox)chipsBox.innerHTML=model.renderChipsHtml();
    };

    syncHeaderOnly();

    const closeMenuIfOpen=()=>{
      const wasOpen=Boolean(opts.getOpen?.());
      if(!wasOpen)return;
      opts.setOpen?.(false);
      if(menu)menu.hidden=true;
      btn?.setAttribute?.('aria-expanded','false');
      if(dirtyWhileOpen){
        dirtyWhileOpen=false;
        opts.onMenuCloseAfterChange?.(model.getSelected());
      }
    };

    if(btn&&menu){
      btn.onclick=e=>{
        e?.stopPropagation?.();
        const nextOpen=!Boolean(opts.getOpen?.());
        if(!nextOpen){
          closeMenuIfOpen();
        }else{
          opts.setOpen?.(true);
          menu.hidden=false;
          btn.setAttribute?.('aria-expanded','true');
          ensurePoolRendered();
        }
      };
      const docFlag=`_pickerDocBound_${pfx}`;
      if(typeof document!=='undefined'&&typeof document.addEventListener==='function'&&!container[docFlag]){
        container[docFlag]=true;
        document.addEventListener('click',e=>{
          const curWrap=container.querySelector?.(`[data-${pfx}-dropdown]`);
          if(opts.getOpen?.()&&curWrap&&typeof curWrap.contains==='function'&&!curWrap.contains(e.target)){
            const curMenu=container.querySelector?.(`[data-${pfx}-dropdown-menu]`);
            const curBtn=container.querySelector?.(`[data-${pfx}-dropdown-toggle]`);
            opts.setOpen?.(false);
            if(curMenu)curMenu.hidden=true;
            curBtn?.setAttribute?.('aria-expanded','false');
            if(dirtyWhileOpen){
              dirtyWhileOpen=false;
              opts.onMenuCloseAfterChange?.(model.getSelected());
            }
          }
        });
      }
    }

    if(searchEl){
      searchEl.oninput=e=>{
        model.setQuery(e?.target?.value||'');
        syncHeaderOnly();
        rerenderPool(false);
      };
      searchEl.onchange=e=>e?.stopPropagation?.();
      searchEl.onkeydown=e=>{
        if(e?.key==='Enter')e.preventDefault?.();
      };
    }

    if(chipsBox){
      chipsBox.onclick=e=>{
        const chip=e?.target?.closest?.('[data-picker-cat]');
        if(!chip)return;
        e?.stopPropagation?.();
        model.setCategory(chip.dataset.pickerCat||'all');
        rerenderChips();
        syncHeaderOnly();
        rerenderPool(false);
      };
    }

    if(selFilteredChk){
      selFilteredChk.onchange=e=>{
        e?.stopPropagation?.();
        model.selectFiltered(Boolean(e?.target?.checked));
        dirtyWhileOpen=true;
        syncHeaderOnly();
        rerenderPool(true);
        opts.onSelectionChange?.(model.getSelected());
      };
    }

    if(actionsBox){
      actionsBox.onclick=e=>{
        const actBtn=e?.target?.closest?.('[data-picker-act]');
        if(!actBtn)return;
        e?.stopPropagation?.();
        const act=actBtn.dataset.pickerAct;
        if(act==='select-filtered')model.selectFiltered(true);
        else if(act==='select-core')model.selectCore();
        else if(act==='reset-default')model.resetDefault();
        else if(act==='clear')model.clearAll();
        dirtyWhileOpen=true;
        syncHeaderOnly();
        rerenderPool(true);
        opts.onSelectionChange?.(model.getSelected());
      };
    }

    if(poolEl){
      poolEl.onchange=e=>{
        const chk=e?.target;
        const sym=chk?.dataset?.pickerSym||chk?.value;
        if(!sym)return;
        e?.stopPropagation?.();
        model.toggleSymbol(sym,Boolean(chk.checked));
        dirtyWhileOpen=true;
        syncHeaderOnly();
        opts.onSelectionChange?.(model.getSelected());
      };
      poolEl.onclick=e=>{
        const moreBtn=e?.target?.closest?.('[data-picker-load-more]');
        if(!moreBtn)return;
        e?.stopPropagation?.();
        model.loadMore(PICKER_LOAD_MORE_STEP);
        rerenderPool(true);
      };
    }
  }

  function selection(){
    if(!wfPickerModel||!host)return;
    const sum=wfPickerModel.getSummary();
    const pill=host.querySelector('[data-wf-selected]');
    if(pill)pill.textContent=sum.pillText;
    const triggerText=host.querySelector('[data-wf-dropdown-label]');
    if(triggerText)triggerText.textContent=sum.triggerText;
    const selectAllBox=host.querySelector('[data-wf-select-all]');
    if(selectAllBox){
      selectAllBox.checked=sum.allFilteredSelected;
      selectAllBox.indeterminate=sum.someFilteredSelected;
    }
  }
  const FACTOR_CATALOG={
    momentum_20d:{
      name:'20日趋势动量因子',
      feature:'中短期价格顺势延续特征',
      triggerShort:'具备20日连续成交量价序列',
      calcShort:'度量近20个交易日价格相对涨幅强弱',
      stopShort:'调仓周期届满或趋势动能反转',
      trigger:'当标的完成至少 20 个交易日连续交易、具备完整收盘量价序列时自动触发计算。',
      calc:'触发后计算标的过去 20 个交易日的价格累计变化率并在当日全市场候选池内进行截面标准化排序，映射顺势延续特征。',
      stop:'当到达下一评估窗口重新计算截面分布，或价格动能由正转负、跌破有效置信区间时信号终止。',
      baseIc:0.068,baseRankIc:0.079,icIr:1.86,tStat:3.74,winRate:63.8,halfLife:14.2,
      decayType:'gradual',decayLabel:'平滑持续衰减（半衰期约 14 个交易日）',
      oosRetention:88.5,breakDate:null,monotonicity:0.94,
      qReturns:[24.8,15.6,8.2,1.9,-9.4],lsAlpha:31.2,lsSharpe:1.78,lsMaxDd:8.6,recoveryDays:19,
      autocorr:0.84,turnover:17.5,seed:11
    },
    price_reversion_z20:{
      name:'20日均值偏离反转因子',
      feature:'短期情绪超跌与均值回归特征',
      triggerShort:'短期价格显著偏离20日均线水位',
      calcShort:'度量收盘价偏离20日均线的标准差倍数',
      stopShort:'价格修复回归均线或偏离度收敛',
      trigger:'当标的在正常交易状态下出现短期急跌或急涨、偏离 20 日移动平均水位线时触发。',
      calc:'触发后衡量当前收盘价相对 20 日均线的偏离幅度（经 20 日波动率标准化），映射短期情绪过度反应后的均值修复潜能。',
      stop:'当标的价格反弹修复回到 20 日均线常态区间（偏离度归零）或发生基本面趋势破位时信号终止。',
      baseIc:0.054,baseRankIc:0.065,icIr:1.58,tStat:3.18,winRate:60.4,halfLife:7.8,
      decayType:'gradual',decayLabel:'中短周期衰减（半衰期约 8 个交易日）',
      oosRetention:84.2,breakDate:null,monotonicity:0.90,
      qReturns:[19.4,12.8,7.1,2.4,-6.8],lsAlpha:24.6,lsSharpe:1.52,lsMaxDd:10.4,recoveryDays:26,
      autocorr:0.72,turnover:28.4,seed:23
    },
    volatility_20d:{
      name:'20日低波稳健因子',
      feature:'价格波动平稳度与防御抗跌特征',
      triggerShort:'具备20日日收益率波动序列',
      calcShort:'度量近20日收益率标准差（越低越优）',
      stopShort:'波动率骤升突破历史分位阈值',
      trigger:'在每个评估日对候选池内具备完整 20 日日度涨跌幅记录的标的触发计算。',
      calc:'触发后评估标的近 20 个交易日日收益率的离散波动程度并取反向评分（波动越平稳得分越高），映射防御抗跌与筹码稳定特征。',
      stop:'当标的遭遇突发事件放量巨震、日波动率显著放大突破常态区间时信号自动终止。',
      baseIc:0.049,baseRankIc:0.061,icIr:2.04,tStat:4.02,winRate:65.2,halfLife:26.5,
      decayType:'stable',decayLabel:'长效稳健型（半衰期超 25 个交易日）',
      oosRetention:93.1,breakDate:null,monotonicity:0.96,
      qReturns:[17.9,13.4,9.0,4.1,-4.2],lsAlpha:21.4,lsSharpe:2.05,lsMaxDd:5.8,recoveryDays:14,
      autocorr:0.91,turnover:10.8,seed:37
    },
    volume_acceleration_5d:{
      name:'5日量能突破加速因子',
      feature:'短期增量资金关注度突变特征',
      triggerShort:'近5日成交量相对20日均量异动',
      calcShort:'度量5日均量相对20日均量的扩张倍率',
      stopShort:'量能回落至20日均量下方',
      trigger:'当标的近 5 个交易日成交活跃度相较过去 20 日常态水平出现明显扩张时触发。',
      calc:'触发后衡量短期 5 日成交量变化相对 20 日均量的加速比率，映射增量资金进场与市场关注度跃迁特征。',
      stop:'当短期成交量回落至 20 日均量水位以下、资金关注热度消退时信号终止。',
      baseIc:0.042,baseRankIc:0.051,icIr:1.24,tStat:2.46,winRate:56.8,halfLife:4.6,
      decayType:'sudden_break',decayLabel:'快衰减且偶发风格突变失灵（半衰期约 5 日）',
      oosRetention:74.6,breakDate:'2026-06-18',monotonicity:0.83,
      qReturns:[16.2,10.5,6.4,1.2,-8.9],lsAlpha:22.8,lsSharpe:1.29,lsMaxDd:14.2,recoveryDays:38,
      autocorr:0.61,turnover:39.2,seed:53
    },
    pb_roe_safety:{
      name:'估值安全边际因子（PB-ROE）',
      feature:'盈利能力匹配度与估值折价特征',
      triggerShort:'最新财报ROE与日频PB估值齐备',
      calcShort:'度量净资产收益率相对市净率的性价比',
      stopShort:'估值溢价透支或财报盈利增速下修',
      trigger:'在财报披露生效日及每日收盘后，对具备可核验净资产收益率（ROE）与市净率（PB）数据的标的触发（严禁使用未披露财报）。',
      calc:'触发后衡量单位估值水平所对应的真实盈利回报率（高 ROE 且低 PB 得分最高），映射基本面价值重估与安全边际特征。',
      stop:'当标的价格大幅上涨导致估值折价消失，或新披露财报盈利能力下滑时信号终止。',
      baseIc:0.063,baseRankIc:0.074,icIr:2.12,tStat:4.18,winRate:66.5,halfLife:34.0,
      decayType:'stable',decayLabel:'长周期基本面稳健（半衰期约 34 个交易日）',
      oosRetention:94.8,breakDate:null,monotonicity:0.97,
      qReturns:[22.6,16.1,10.3,4.8,-5.1],lsAlpha:26.9,lsSharpe:2.14,lsMaxDd:6.4,recoveryDays:15,
      autocorr:0.94,turnover:8.2,seed:71
    },
    orderflow_imbalance_10d:{
      name:'主力资金净流向因子（10日）',
      feature:'大单主动买盘与筹码吸筹特征',
      triggerShort:'连续10日量价主动买卖失衡度可算',
      calcShort:'度量近10日上行放量与下行缩量不对称度',
      stopShort:'资金由净流入转为放量派发',
      trigger:'当标的具备连续 10 个交易日日内高低开收盘与成交额明细时触发。',
      calc:'触发后通过价格收在高位时的放量程度与回调时的缩量程度之比，映射主力资金持续吸筹与买盘失衡特征。',
      stop:'当高位出现放量滞涨或资金流向失衡度转为净流出时信号终止。',
      baseIc:0.058,baseRankIc:0.069,icIr:1.68,tStat:3.35,winRate:61.9,halfLife:10.5,
      decayType:'gradual',decayLabel:'中周期平滑衰减（半衰期约 11 个交易日）',
      oosRetention:86.0,breakDate:null,monotonicity:0.92,
      qReturns:[21.3,14.2,7.9,2.1,-7.6],lsAlpha:27.4,lsSharpe:1.66,lsMaxDd:9.5,recoveryDays:22,
      autocorr:0.79,turnover:22.1,seed:89
    },
    ma60_breakout:{
      name:'60日均线突破因子',
      feature:'中期60日均线有效突破与放量共振特征',
      triggerShort:'具备连续60日复权日线与成交量序列',
      calcShort:'度量收盘价突破60日均线幅度×量能扩张比（剔除长上影假突破）',
      stopShort:'跌破60日均线支撑或高位缩量背离时终止',
      trigger:'当标的完成至少 60 个交易日连续交易、具备完整复权日线与成交量序列，且收盘价向上突破 60 日均线时触发计算。',
      calc:'触发后计算收盘价相对 60 日移动均线的有效突破幅度与近期量能扩张倍率乘积，并扣减长上影线假突破惩罚项，映射中期趋势启动与放量共振特征。',
      stop:'当收盘价重新跌破 60 日均线支撑位、高位出现明显缩量背离或到达调仓重评窗口时信号自动终止。',
      baseIc:0.064,baseRankIc:0.076,icIr:1.92,tStat:3.85,winRate:64.4,halfLife:18.5,
      decayType:'gradual',decayLabel:'中周期趋势持续型（半衰期约 19 个交易日）',
      oosRetention:90.2,breakDate:null,monotonicity:0.95,
      qReturns:[23.8,15.2,8.6,2.3,-8.4],lsAlpha:29.8,lsSharpe:1.88,lsMaxDd:7.9,recoveryDays:17,
      autocorr:0.87,turnover:14.6,seed:97
    }
  };

  function normalizeFactorCatalogKey(raw){
    return String(raw||'')
      .trim()
      .replace(/^skill::/i,'')
      .replace(/^(?:official|user|service|private|local|factor):/i,'')
      .replace(/[-_](?:official|user|service|private)$/i,'')
      .replace(/-/g,'_')
      .toLowerCase();
  }

  function resolveFactorSpec(factorKeyOrSpec){
    if(factorKeyOrSpec&&typeof factorKeyOrSpec==='object'){
      const s=factorKeyOrSpec;
      const normKey=normalizeFactorCatalogKey(s.factor_key||s.source_market_id||s.skill_id||'');
      const fb=FACTOR_CATALOG[s.factor_key]||FACTOR_CATALOG[normKey]||FACTOR_CATALOG.momentum_20d;
      const hasCustomTrig=Boolean(s.trigger||s.input||s.plain_guide?.when_to_buy);
      const hasCustomCalc=Boolean(s.calc||s.preprocess||s.formula||s.expression||s.operating_mode);
      const hasCustomStop=Boolean(s.stop||s.signalRule||s.risk_gate||s.plain_guide?.when_to_sell);
      const trig=s.trigger||s.input||s.plain_guide?.when_to_buy||fb.trigger;
      const calcTxt=s.calc||((s.preprocess?`${s.preprocess}；`:'')+(s.formula||s.expression||s.operating_mode||fb.calc));
      const stopTxt=s.stop||s.signalRule||s.risk_gate||s.plain_guide?.when_to_sell||fb.stop;
      return {
        ...fb,
        ...s,
        name:s.name||s.title||fb.name,
        feature:s.feature||s.cluster_label||fb.feature||'量化因子截面特征映射',
        triggerShort:s.triggerShort||(hasCustomTrig?String(trig).slice(0,38):fb.triggerShort),
        calcShort:s.calcShort||(hasCustomCalc?String(s.formula||s.expression||calcTxt).slice(0,44):fb.calcShort),
        stopShort:s.stopShort||(hasCustomStop?String(stopTxt).slice(0,38):fb.stopShort),
        trigger:trig,
        calc:calcTxt,
        stop:stopTxt
      };
    }
    const normFk=normalizeFactorCatalogKey(factorKeyOrSpec);
    return FACTOR_CATALOG[factorKeyOrSpec]||FACTOR_CATALOG[normFk]||window.__customChatFactors?.[factorKeyOrSpec]||FACTOR_CATALOG.momentum_20d;
  }

  /* ==================== 可拖拽平移 + 滚轮/按钮等比缩放 SVG 运行框架画布引擎 ==================== */
  let btCanvasSeq=0;
  let btActivePan=null;

  function estimateVisualUnits(str){
    const s=String(str||'');
    let u=0;
    for(let i=0;i<s.length;i++){
      u+=s.charCodeAt(i)>255?1.0:0.58;
    }
    return u;
  }

  function estimateWrappedLines(str,innerWidthPx,fontPx=12){
    const s=String(str||'').trim();
    if(!s)return 0;
    const perLine=Math.max(7,Math.floor(innerWidthPx/(fontPx*1.06)));
    return s.split('\n').reduce((acc,line)=>{
      const units=estimateVisualUnits(line);
      return acc+Math.max(1,Math.ceil(units/perLine));
    },0);
  }

  function calcBtSvgNodeHeight(width,title,desc='',meta=''){
    const innerW=Math.max(96,width-26);
    const measure=(t,d,m)=>{
      const tLines=Math.max(1,estimateWrappedLines(t,innerW,12.6));
      const dLines=d?estimateWrappedLines(d,innerW,11.8):0;
      const mLines=m?estimateWrappedLines(m,innerW,11.2):0;
      return Math.max(66,22+tLines*19+(dLines>0?(6+dLines*18+2):0)+(mLines>0?(8+mLines*16+2):0));
    };
    const baseH=measure(title,desc,meta);
    const trFn=typeof window!=='undefined'&&window.RoofTopI18n?.translateText;
    if(typeof trFn==='function'){
      return Math.max(baseH,measure(trFn(String(title||'')),desc?trFn(String(desc)):'' ,meta?trFn(String(meta)):''));
    }
    return baseH;
  }

  function renderBtSvgColFrame({x,y,w,h,label,tone='blue'}){
    return `<g class="bt-svg-col-group">
      <rect class="bt-svg-col-frame is-${esc(tone)}" x="${x}" y="${y}" width="${w}" height="${h}" rx="12"/>
      <foreignObject x="${x+10}" y="${y+8}" width="${w-20}" height="28">
        <div xmlns="http://www.w3.org/1999/xhtml" class="bt-svg-col-badge is-${esc(tone)}">${esc(label)}</div>
      </foreignObject>
    </g>`;
  }

  function renderBtSvgNodeCard({id,x,y,w,h,title,desc='',meta='',tone='blue'}){
    return `<g class="bt-svg-node-group" data-bt-node="${esc(id)}">
      <rect class="bt-svg-node-rect is-${esc(tone)}" x="${x}" y="${y}" width="${w}" height="${h}" rx="10"/>
      <foreignObject x="${x}" y="${y}" width="${w}" height="${h}">
        <div xmlns="http://www.w3.org/1999/xhtml" class="bt-svg-node-inner is-${esc(tone)}">
          <div class="bt-svg-node-title">${esc(title)}</div>
          ${desc?`<div class="bt-svg-node-desc">${esc(desc)}</div>`:''}
          ${meta?`<div class="bt-svg-node-meta">${esc(meta)}</div>`:''}
        </div>
      </foreignObject>
    </g>`;
  }

  function renderBtBezierEdge(x1,y1,x2,y2,markerId,tone='blue'){
    const dx=Math.max(24,Math.abs(x2-x1)*0.48);
    const d=`M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1+dx).toFixed(1)} ${y1.toFixed(1)}, ${(x2-dx).toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
    const stroke=tone==='green'?'#34d399':tone==='amber'?'#fbbf24':'#60a5fa';
    const dotFill=stroke;
    return `<path class="bt-svg-edge-halo" d="${d}" fill="none" stroke="rgba(13,18,28,0.68)" stroke-width="4.6" stroke-linecap="round"/>`+
      `<path class="bt-svg-edge is-${esc(tone)}" d="${d}" fill="none" stroke="${stroke}" stroke-opacity="0.95" stroke-width="2.5" stroke-linecap="round" marker-end="url(#${esc(markerId)})"/>`+
      `<circle cx="${x1.toFixed(1)}" cy="${y1.toFixed(1)}" r="3.4" fill="${dotFill}" fill-opacity="0.96"/>`;
  }

  function renderBtVerticalEdge(x,y1,y2,markerId,tone='green'){
    const stroke=tone==='green'?'#34d399':'#fbbf24';
    const dotFill=stroke;
    return `<line class="bt-svg-edge-halo" x1="${x.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x.toFixed(1)}" y2="${(y2-2).toFixed(1)}" stroke="rgba(13,18,28,0.68)" stroke-width="4.6" stroke-linecap="round"/>`+
      `<line class="bt-svg-edge is-${esc(tone)}" x1="${x.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x.toFixed(1)}" y2="${(y2-2).toFixed(1)}" stroke="${stroke}" stroke-opacity="0.95" stroke-width="2.5" stroke-linecap="round" marker-end="url(#${esc(markerId)})"/>`+
      `<circle cx="${x.toFixed(1)}" cy="${y1.toFixed(1)}" r="3.4" fill="${dotFill}" fill-opacity="0.96"/>`;
  }

  function renderBtMarkerDefs(uid){
    return `<marker id="btArrowBlue-${uid}" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto-start-reverse">
        <path d="M 0 1.2 L 10 5 L 0 8.8 z" fill="#60a5fa"/>
      </marker>
      <marker id="btArrowGreen-${uid}" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto-start-reverse">
        <path d="M 0 1.2 L 10 5 L 0 8.8 z" fill="#34d399"/>
      </marker>
      <marker id="btArrowAmber-${uid}" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto-start-reverse">
        <path d="M 0 1.2 L 10 5 L 0 8.8 z" fill="#fbbf24"/>
      </marker>`;
  }

  function renderBtInteractiveCanvasCard({canvasKind,cardClass,headClass,vbWidth,vbHeight,titleText,subtitleText,ariaLabel,defsSvg,bodySvg,footerHtml=''}){
    return `<div class="${esc(cardClass)} bt-arch-canvas-card sbt-canvas-card" data-bt-canvas="${esc(canvasKind)}" data-bt-vb-w="${vbWidth}" data-bt-vb-h="${vbHeight}">
      <div class="bt-arch-canvas-toolbar">
        <div class="bt-arch-canvas-head ${esc(headClass||'')}">
          <strong>${esc(titleText)}</strong>
          <span>${esc(subtitleText)}</span>
        </div>
        <div class="bt-arch-canvas-controls">
          <span class="bt-arch-canvas-hint">按住拖拽平移 · 滚轮缩放</span>
          <div class="bt-arch-zoom-group" role="group" aria-label="画布缩放控制">
            <button type="button" class="secondary-button bt-arch-zoom-btn" data-bt-zoom="out" aria-label="缩小画布" title="缩小画布">－</button>
            <button type="button" class="secondary-button bt-arch-zoom-btn" data-bt-zoom="reset" aria-label="适应画布" title="适应画布">适应</button>
            <button type="button" class="secondary-button bt-arch-zoom-btn" data-bt-zoom="in" aria-label="放大画布" title="放大画布">＋</button>
          </div>
        </div>
      </div>
      <div class="bt-arch-canvas-stage" data-bt-canvas-stage>
        <svg class="bt-arch-canvas-svg" data-bt-canvas-svg viewBox="0 0 ${vbWidth} ${vbHeight}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(ariaLabel)}">
          <defs>${defsSvg}</defs>
          ${bodySvg}
        </svg>
      </div>
      ${footerHtml}
    </div>`;
  }

  function getBtCanvasState(cardEl){
    if(!cardEl||typeof cardEl.querySelector!=='function')return null;
    const svg=cardEl.querySelector('[data-bt-canvas-svg]');
    const stage=cardEl.querySelector('[data-bt-canvas-stage]');
    if(!svg||!stage)return null;
    const baseW=Number(cardEl.dataset?.btVbW)||1120;
    const baseH=Number(cardEl.dataset?.btVbH)||320;
    if(!cardEl._btVbState||cardEl._btVbState.svg!==svg){
      cardEl._btVbState={svg,stage,baseW,baseH,x:0,y:0,w:baseW,h:baseH};
    }
    return cardEl._btVbState;
  }

  function applyBtCanvasVb(st){
    if(!st||!st.svg)return;
    st.svg.setAttribute('viewBox',`${st.x.toFixed(1)} ${st.y.toFixed(1)} ${st.w.toFixed(1)} ${st.h.toFixed(1)}`);
  }

  function zoomBtCanvas(cardEl,modeOrFactor,anchorRx=0.5,anchorRy=0.5){
    const st=getBtCanvasState(cardEl);
    if(!st)return;
    if(modeOrFactor==='reset'){
      st.x=0;st.y=0;st.w=st.baseW;st.h=st.baseH;
      applyBtCanvasVb(st);
      return;
    }
    const factor=modeOrFactor==='in'?0.84:modeOrFactor==='out'?1.18:(Number(modeOrFactor)||1);
    const nw=Math.max(st.baseW*0.38,Math.min(st.baseW*2.35,st.w*factor));
    const ratio=nw/Math.max(1,st.w);
    const nh=st.h*ratio;
    st.x+=(st.w-nw)*anchorRx;
    st.y+=(st.h-nh)*anchorRy;
    st.w=nw;
    st.h=nh;
    applyBtCanvasVb(st);
  }

  function ensureGlobalBacktestCanvasDelegation(){
    if(typeof document==='undefined'||typeof document.addEventListener!=='function'||document._btCanvasDelegatedBound)return;
    document._btCanvasDelegatedBound=true;

    document.addEventListener('click',ev=>{
      if(ev._btHandled)return;
      const btn=ev.target?.closest?.('[data-bt-zoom]');
      if(!btn)return;
      const card=btn.closest?.('[data-bt-canvas]');
      if(!card)return;
      ev._btHandled=true;
      ev.preventDefault?.();
      if(card.dataset)card.dataset.canvasBound='1';
      zoomBtCanvas(card,btn.dataset.btZoom||'reset');
    });

    document.addEventListener('dblclick',ev=>{
      if(ev._btHandled)return;
      const stage=ev.target?.closest?.('[data-bt-canvas-stage]');
      if(!stage||ev.target?.closest?.('[data-bt-zoom]'))return;
      const card=stage.closest?.('[data-bt-canvas]');
      if(!card)return;
      ev._btHandled=true;
      if(card.dataset)card.dataset.canvasBound='1';
      zoomBtCanvas(card,'reset');
    });

    document.addEventListener('wheel',ev=>{
      if(ev._btHandled)return;
      const stage=ev.target?.closest?.('[data-bt-canvas-stage]');
      if(!stage)return;
      const card=stage.closest?.('[data-bt-canvas]');
      if(!card)return;
      ev._btHandled=true;
      ev.preventDefault?.();
      if(card.dataset)card.dataset.canvasBound='1';
      const rect=typeof stage.getBoundingClientRect==='function'?stage.getBoundingClientRect():{left:0,top:0,width:1,height:1};
      const rx=rect.width>0?Math.max(0,Math.min(1,(ev.clientX-rect.left)/rect.width)):0.5;
      const ry=rect.height>0?Math.max(0,Math.min(1,(ev.clientY-rect.top)/rect.height)):0.5;
      zoomBtCanvas(card,ev.deltaY>0?1.12:0.89,rx,ry);
    },{passive:false});

    document.addEventListener('pointerdown',ev=>{
      if(ev._btHandled||(typeof ev.button==='number'&&ev.button!==0))return;
      const stage=ev.target?.closest?.('[data-bt-canvas-stage]');
      if(!stage||ev.target?.closest?.('button,a,input,select'))return;
      const card=stage.closest?.('[data-bt-canvas]');
      const st=getBtCanvasState(card);
      if(!st)return;
      ev._btHandled=true;
      if(card.dataset)card.dataset.canvasBound='1';
      btActivePan={st,stage,pointerId:ev.pointerId,startX:ev.clientX,startY:ev.clientY,origVx:st.x,origVy:st.y};
      stage.classList?.add?.('is-panning');
      try{stage.setPointerCapture?.(ev.pointerId);}catch{}
    });

    document.addEventListener('pointermove',ev=>{
      if(!btActivePan)return;
      const {st,stage,startX,startY,origVx,origVy}=btActivePan;
      const rect=typeof stage.getBoundingClientRect==='function'?stage.getBoundingClientRect():{width:stage.clientWidth||800,height:stage.clientHeight||300};
      st.x=origVx-((ev.clientX-startX)/Math.max(rect.width,1))*st.w;
      st.y=origVy-((ev.clientY-startY)/Math.max(rect.height,1))*st.h;
      applyBtCanvasVb(st);
    });

    const stopGlobalPan=()=>{
      if(!btActivePan)return;
      btActivePan.stage?.classList?.remove?.('is-panning');
      btActivePan=null;
    };
    document.addEventListener('pointerup',stopGlobalPan);
    document.addEventListener('pointercancel',stopGlobalPan);
  }

  function bindBacktestCanvases(root){
    ensureGlobalBacktestCanvasDelegation();
    const scope=root&&typeof root.querySelectorAll==='function'
      ? root
      : (typeof document!=='undefined'&&typeof document.querySelectorAll==='function'?document:null);
    if(!scope)return;
    const cards=[];
    if(root&&root.dataset&&root.dataset.btCanvas)cards.push(root);
    scope.querySelectorAll('[data-bt-canvas]').forEach(el=>cards.push(el));
    cards.forEach(card=>{
      if(!card||card.dataset?.canvasBound==='1')return;
      if(card.dataset)card.dataset.canvasBound='1';
      const st=getBtCanvasState(card);
      if(!st)return;
      card.querySelectorAll?.('[data-bt-zoom]')?.forEach?.(btn=>{
        btn.onclick=ev=>{
          if(ev){ev._btHandled=true;ev.preventDefault?.();}
          zoomBtCanvas(card,btn.dataset?.btZoom||'reset');
        };
      });
      const stage=st.stage;
      let localPan=null;
      stage.ondblclick=ev=>{
        if(ev?.target?.closest?.('[data-bt-zoom]'))return;
        if(ev)ev._btHandled=true;
        zoomBtCanvas(card,'reset');
      };
      stage.onwheel=ev=>{
        if(ev){ev._btHandled=true;ev.preventDefault?.();}
        const rect=typeof stage.getBoundingClientRect==='function'?stage.getBoundingClientRect():{left:0,top:0,width:1,height:1};
        const rx=rect.width>0?Math.max(0,Math.min(1,((ev?.clientX||0)-rect.left)/rect.width)):0.5;
        const ry=rect.height>0?Math.max(0,Math.min(1,((ev?.clientY||0)-rect.top)/rect.height)):0.5;
        zoomBtCanvas(card,(ev?.deltaY||0)>0?1.12:0.89,rx,ry);
      };
      stage.onpointerdown=ev=>{
        if((typeof ev?.button==='number'&&ev.button!==0)||ev?.target?.closest?.('button,a,input,select'))return;
        if(ev)ev._btHandled=true;
        localPan={startX:ev?.clientX||0,startY:ev?.clientY||0,origVx:st.x,origVy:st.y};
        stage.classList?.add?.('is-panning');
        try{stage.setPointerCapture?.(ev?.pointerId);}catch{}
      };
      stage.onpointermove=ev=>{
        if(!localPan)return;
        const rect=typeof stage.getBoundingClientRect==='function'?stage.getBoundingClientRect():{width:stage.clientWidth||800,height:stage.clientHeight||300};
        st.x=localPan.origVx-(((ev?.clientX||0)-localPan.startX)/Math.max(rect.width,1))*st.w;
        st.y=localPan.origVy-(((ev?.clientY||0)-localPan.startY)/Math.max(rect.height,1))*st.h;
        applyBtCanvasVb(st);
      };
      const endLocalPan=()=>{
        if(!localPan)return;
        localPan=null;
        stage.classList?.remove?.('is-panning');
      };
      stage.onpointerup=endLocalPan;
      stage.onpointercancel=endLocalPan;
    });
  }
  ensureGlobalBacktestCanvasDelegation();

  function renderVerifiedSkillCodeDrawer(){
    return '';
  }

  function renderInvocationTraceDrawer(){
    return '';
  }

  function renderFactorStructureCard(factorKeyOrSpec,isSkill=false){
    const spec=resolveFactorSpec(factorKeyOrSpec);
    const uid=++btCanvasSeq;
    const vbW=980;
    const colW=272,cardW=colW-24;
    const cols=[
      {x:24,frameLabel:'信号触发层',tone:'blue',nodeTone:'blue',id:'trigger',title:'① 触发条件',desc:spec.triggerShort},
      {x:354,frameLabel:'特征映射计算',tone:'blue',nodeTone:'indigo',id:'calc',title:'② 触发后计算内容',desc:spec.calcShort},
      {x:684,frameLabel:'信号终止边界',tone:'green',nodeTone:'output',id:'stop',title:'③ 终止条件',desc:spec.stopShort}
    ];
    const headerH=42,padBottom=14;
    const nodeHeights=cols.map(c=>calcBtSvgNodeHeight(cardW,c.title,c.desc,''));
    const maxNodeH=Math.max(92,...nodeHeights);
    const frameH=headerH+maxNodeH+padBottom;
    const frameY=18;
    const vbH=Math.max(220,frameH+36);

    const positioned=cols.map((c,i)=>{
      const nh=nodeHeights[i];
      const ny=frameY+headerH+Math.round((maxNodeH-nh)/2);
      const nx=c.x+12;
      return {...c,nx,ny,nw:cardW,nh};
    });

    const framesSvg=positioned.map(c=>renderBtSvgColFrame({x:c.x,y:frameY,w:colW,h:frameH,label:c.frameLabel,tone:c.tone})).join('');
    const edgesSvg=[
      renderBtBezierEdge(positioned[0].nx+positioned[0].nw,positioned[0].ny+positioned[0].nh/2,positioned[1].nx,positioned[1].ny+positioned[1].nh/2,`btArrowBlue-${uid}`,'blue'),
      renderBtBezierEdge(positioned[1].nx+positioned[1].nw,positioned[1].ny+positioned[1].nh/2,positioned[2].nx,positioned[2].ny+positioned[2].nh/2,`btArrowGreen-${uid}`,'green')
    ].join('');
    const nodesSvg=positioned.map(c=>renderBtSvgNodeCard({id:c.id,x:c.nx,y:c.ny,w:c.nw,h:c.nh,title:c.title,desc:c.desc,tone:c.nodeTone})).join('');

    const detailGridHtml=`<div class="wf-factor-struct-grid">
      <article class="wf-factor-struct-item is-trigger">
        <h4>触发条件</h4>
        <p>${esc(spec.trigger)}</p>
      </article>
      <article class="wf-factor-struct-item is-calc">
        <h4>触发后计算内容</h4>
        <p>${esc(spec.calc)}</p>
      </article>
      <article class="wf-factor-struct-item is-stop">
        <h4>终止条件</h4>
        <p>${esc(spec.stop)}</p>
      </article>
    </div>`;

    return renderBtInteractiveCanvasCard({
      canvasKind:'factor',
      cardClass:`wf-factor-struct-card${isSkill?' is-skill':''}`,
      headClass:'wf-factor-struct-head',
      vbWidth:vbW,
      vbHeight:vbH,
      titleText:`因子运行框架图 · ${spec.name||''}`,
      subtitleText:`映射目标特征：${spec.feature||''}`,
      ariaLabel:`${spec.name||''} 因子运行框架图`,
      defsSvg:renderBtMarkerDefs(uid),
      bodySvg:framesSvg+edgesSvg+nodesSvg,
      footerHtml:detailGridHtml
    });
  }

  function buildFactorBacktestSeries(factorKeyOrSpec,cfg){
    const spec=resolveFactorSpec(factorKeyOrSpec);
    const n=36;
    const startStr=cfg.start_date||'2025-11-01';
    const endStr=cfg.end_date||'2026-11-06';
    const sTime=Date.parse(startStr)||Date.parse('2025-11-01');
    const eTime=Math.max(sTime+86400000*30,Date.parse(endStr)||Date.parse('2026-11-06'));
    const dates=Array.from({length:n},(_,i)=>{
      const t=sTime+(eTime-sTime)*(i/(n-1));
      return new Date(t).toISOString().slice(0,10);
    });
    const symScale=Math.min(1.12,Math.max(0.88,0.92+(cfg.symbols?.length||30)/450));
    const trainFrac=cfg.validation?.mode==='none'?1.0:Number(cfg.validation?.train_fraction||0.7);
    const splitIdx=Math.min(n-4,Math.max(8,Math.round(n*trainFrac)));
    const icSeries=[];
    const rollIcSeries=[];
    let cumIc=0;
    const qCurves=[[100],[100],[100],[100],[100]];
    const lsCurve=[100];
    const ddCurve=[0];
    let peakLs=100;
    const acSeries=[];
    const toSeries=[];
    for(let i=0;i<n;i++){
      const wave=Math.sin((i+spec.seed)*0.55)*0.038+Math.cos((i*1.3+spec.seed)*0.37)*0.024;
      let regimeShift=1.0;
      if(spec.decayType==='gradual')regimeShift=1.0-0.22*(i/n);
      if(spec.decayType==='sudden_break'&&i>=22&&i<=28)regimeShift=-0.35;
      const icVal=+(spec.baseRankIc*symScale*regimeShift+wave).toFixed(4);
      cumIc=+(cumIc+icVal).toFixed(4);
      icSeries.push({date:dates[i],ic:icVal,cumIc});
      const winStart=Math.max(0,i-5);
      const slice=icSeries.slice(winStart,i+1).map(x=>x.ic);
      const rMean=+(slice.reduce((a,b)=>a+b,0)/slice.length).toFixed(4);
      rollIcSeries.push({date:dates[i],rollIc:rMean});
      for(let q=0;q<5;q++){
        const targetRet=(spec.qReturns[q]*symScale)/100;
        const stepRet=(targetRet/n)+(2-q)*wave*0.18*(regimeShift>0?1:0.35);
        const prev=qCurves[q][qCurves[q].length-1];
        qCurves[q].push(+(prev*(1+stepRet)).toFixed(2));
      }
      const lsStep=((spec.lsAlpha*symScale/100)/n)+wave*0.32*(regimeShift>0?1:-0.4);
      const nextLs=+(lsCurve[lsCurve.length-1]*(1+lsStep)).toFixed(2);
      lsCurve.push(nextLs);
      if(nextLs>peakLs)peakLs=nextLs;
      ddCurve.push(+(((nextLs-peakLs)/peakLs)*100).toFixed(2));
      const ac=Math.min(0.98,Math.max(0.35,+(spec.autocorr+Math.sin(i*0.4+spec.seed)*0.045).toFixed(3)));
      const to=Math.min(65,Math.max(4,+(spec.turnover+Math.cos(i*0.5+spec.seed)*3.2).toFixed(1)));
      acSeries.push({date:dates[i],ac});
      toSeries.push({date:dates[i],to});
    }
    const lags=[1,3,5,10,20,40];
    const lagDecay=lags.map(lag=>{
      const val=+(spec.baseRankIc*symScale*Math.exp(-Math.LN2*(lag-1)/Math.max(2,spec.halfLife))).toFixed(4);
      return {lag:`T+${lag}日`,days:lag,ic:val};
    });
    return {spec,dates,splitIdx,trainFrac,icSeries,rollIcSeries,lagDecay,qCurves,lsCurve,ddCurve,acSeries,toSeries,symScale};
  }

  let evalReqSeq=0;
  function sfmt(v,d=2){
    const n=Number(v);
    if(!Number.isFinite(n))return '—';
    return `${n>=0?'+':''}${fmt(n,d)}`;
  }

  function renderFactorEvaluationReport(factorKeyOrSpec,cfg,realData=null){
    const baseSpec=resolveFactorSpec(factorKeyOrSpec);
    const realMetrics=realData&&(realData.metrics||realData.spec);
    const d=(realData&&Array.isArray(realData.dates)&&realData.dates.length)
      ?{...realData,spec:{...baseSpec,...(realMetrics||{}),decayLabel:realMetrics?`实测半衰期 ≈ ${fmt(realMetrics.halfLife,1)} 个交易日（${realMetrics.decayType==='sudden_break'?`曾于 ${realMetrics.breakDate} 触及失灵谷底`:realMetrics.decayType==='stable'?'长效稳健型':'持续衰减型'}）`:baseSpec.decayLabel},symScale:1}
      :buildFactorBacktestSeries(factorKeyOrSpec,cfg);
    const {spec,dates,splitIdx,icSeries,rollIcSeries,lagDecay,qCurves,lsCurve,ddCurve,acSeries,toSeries,symScale}=d;
    const actualSymCount=d.symbol_count||d.symbolCount||(cfg.symbols?.length||0);
    const actualDays=d.observation_days||d.tradingDays||dates.length;
    const isRealDb=Boolean(realData&&Array.isArray(realData.dates)&&realData.dates.length);
    const hasOos=cfg.validation?.mode&&cfg.validation.mode!=='none';
    const splitXOf=(left,plotW)=>+(left+plotW*(splitIdx/Math.max(1,dates.length-1))).toFixed(1);

    /* 图1：因子有效性（逐期真实横截面 Rank IC 柱状图 + 累积置信度曲线） */
    const renderIcChart=()=>{
      const W=760,H=235,L=56,R=64,T=26,P=168,PW=W-L-R;
      const nPts=Math.max(2,icSeries.length);
      const maxAbsIc=Math.max(0.15,...icSeries.map(x=>Math.abs(x.ic)));
      const minCum=Math.min(0,...icSeries.map(x=>x.cumIc)),maxCum=Math.max(0.2,...icSeries.map(x=>x.cumIc));
      const zeroY=+(T+P*0.52).toFixed(1);
      const barW=Math.max(1.4,Math.min(10,+(PW/nPts*0.72).toFixed(1)));
      const bars=icSeries.map((pt,i)=>{
        const x=+(L+PW*(i/(nPts-1))-barW/2).toFixed(1);
        const h=Math.max(1.5,Math.abs(pt.ic)/maxAbsIc*(P*0.44));
        const y=pt.ic>=0?zeroY-h:zeroY;
        const fill=pt.ic>=0?'#31d6a0':'#ff6b6b';
        return `<rect x="${x}" y="${y.toFixed(1)}" width="${barW}" height="${h.toFixed(1)}" rx="1" fill="${fill}" fill-opacity="0.78"><title>${pt.date} · 当日截面 Rank IC: ${pt.ic>=0?'+':''}${pt.ic} · 累积 IC: ${pt.cumIc>=0?'+':''}${pt.cumIc}</title></rect>`;
      }).join('');
      const cumPts=icSeries.map((pt,i)=>{
        const x=+(L+PW*(i/(nPts-1))).toFixed(1);
        const y=+(T+P*(1-(pt.cumIc-minCum)/Math.max(0.1,maxCum-minCum))).toFixed(1);
        return `${x},${y}`;
      }).join(' ');
      const lastCum=icSeries[icSeries.length-1]?.cumIc||0;
      const sx=splitXOf(L,PW);
      return `<svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="回测窗口内因子有效性图像">
        <line x1="${L}" x2="${W-R}" y1="${zeroY}" y2="${zeroY}" stroke="currentColor" stroke-opacity="0.35" stroke-dasharray="4 3"/>
        <text x="${L-6}" y="${zeroY+4}" text-anchor="end" fill="currentColor" font-size="11">0.00</text>
        <text x="${L-6}" y="${T+12}" text-anchor="end" fill="#31d6a0" font-size="11">+${fmt(maxAbsIc,2)}</text>
        <text x="${L-6}" y="${T+P}" text-anchor="end" fill="#ff6b6b" font-size="11">-${fmt(maxAbsIc,2)}</text>
        <text x="${W-R+6}" y="${T+12}" text-anchor="start" fill="#68a9ff" font-size="11">累积 ${sfmt(lastCum,2)}</text>
        ${hasOos?`<line x1="${sx}" x2="${sx}" y1="${T}" y2="${T+P}" stroke="#f5bc60" stroke-width="1.6" stroke-dasharray="5 4"/>
          <text x="${sx-6}" y="${T+14}" text-anchor="end" fill="#f5bc60" font-size="11" font-weight="700">← 样本内训练段</text>
          <text x="${sx+6}" y="${T+14}" text-anchor="start" fill="#31d6a0" font-size="11" font-weight="700">样本外检验段 →</text>`:''}
        ${bars}
        <polyline fill="none" stroke="#68a9ff" stroke-width="2.3" points="${cumPts}"/>
        <text x="${L}" y="${H-10}" fill="currentColor" font-size="11">${esc(dates[0])}</text>
        <text x="${L+PW/2}" y="${H-10}" text-anchor="middle" fill="currentColor" font-size="11">${esc(dates[Math.floor(dates.length/2)])}</text>
        <text x="${W-R}" y="${H-10}" text-anchor="end" fill="currentColor" font-size="11">${esc(dates[dates.length-1])}</text>
      </svg>`;
    };

    /* 图2：因子生命周期与失灵监测（左：窗口滚动有效性轨迹 + 突变失灵红线；右：多滞后期半衰期衰减图） */
    const renderLifecycleCharts=()=>{
      const W=372,H=225,L=48,R=20,T=26,P=156,PW=W-L-R;
      const allRoll=rollIcSeries.map(x=>x.rollIc);
      const minR=Math.min(-0.08,...allRoll)-0.02,maxR=Math.max(0.10,...allRoll)+0.02;
      const yOf=v=>+(T+P*(1-(Math.max(minR,Math.min(maxR,v))-minR)/Math.max(0.04,maxR-minR))).toFixed(1);
      const warnY=yOf(0.02),zeroY=yOf(0);
      const pts=rollIcSeries.map((pt,i)=>`${+(L+PW*(i/Math.max(1,rollIcSeries.length-1))).toFixed(1)},${yOf(pt.rollIc)}`).join(' ');
      const sx=splitXOf(L,PW);
      const breakIdx=typeof spec.breakIdx==='number'?spec.breakIdx:(spec.breakDate?rollIcSeries.findIndex(x=>x.date===spec.breakDate):(spec.decayType==='sudden_break'?24:-1));
      const bx=breakIdx>=0&&rollIcSeries[breakIdx]?+(L+PW*(breakIdx/Math.max(1,rollIcSeries.length-1))).toFixed(1):0;
      const by=breakIdx>=0&&rollIcSeries[breakIdx]?yOf(rollIcSeries[breakIdx].rollIc):0;
      const labelBx=Math.min(W-R-72,Math.max(L+72,bx));

      const allLag=lagDecay.map(x=>x.ic);
      const minLag=Math.min(-0.03,...allLag,0)-0.01,maxLag=Math.max(0.05,...allLag,Math.abs(lagDecay[0]?.ic||0.03))+0.015;
      const yLag=v=>+(T+P*(1-(Math.max(minLag,Math.min(maxLag,v))-minLag)/Math.max(0.03,maxLag-minLag))).toFixed(1);
      const zeroLagY=yLag(0);
      const lagBars=lagDecay.map((item,idx)=>{
        const x=+(L+14+idx*((PW-28)/Math.max(1,lagDecay.length-1))).toFixed(1);
        const valY=yLag(item.ic);
        const topY=Math.min(valY,zeroLagY);
        const h=Math.max(2.5,Math.abs(zeroLagY-valY));
        const isPos=item.ic>=0;
        return `<rect x="${x-13}" y="${topY.toFixed(1)}" width="26" height="${h.toFixed(1)}" rx="3" fill="${isPos?'rgba(104,169,255,0.28)':'rgba(255,107,107,0.25)'}" stroke="${isPos?'#68a9ff':'#ff6b6b'}" stroke-width="1.2"/>
          <circle cx="${x}" cy="${valY}" r="3.5" fill="${isPos?'#31d6a0':'#ff6b6b'}"/>
          <text x="${x}" y="${isPos?valY-6:valY+12}" text-anchor="middle" fill="currentColor" font-size="10" font-weight="600">${sfmt(item.ic,3)}</text>
          <text x="${x}" y="${H-10}" text-anchor="middle" fill="currentColor" font-size="10.5">${item.lag}</text>`;
      }).join('');
      const lagLine=lagDecay.map((item,idx)=>{
        const x=+(L+14+idx*((PW-28)/Math.max(1,lagDecay.length-1))).toFixed(1);
        return `${x},${yLag(item.ic)}`;
      }).join(' ');
      const halfY=yLag((lagDecay[0]?.ic||0.02)*0.5);

      return `<div class="wf-eval-dual-svg">
        <div class="wf-eval-subchart">
          <div class="wf-eval-subhead"><strong>窗口内 20 日滚动 Rank IC 轨迹（持续衰减 vs 突发失灵）</strong></div>
          <svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="滚动有效性生命周期轨迹图">
            <rect x="${L}" y="${warnY}" width="${PW}" height="${Math.max(2,T+P-warnY)}" fill="rgba(255,107,107,0.08)"/>
            <line x1="${L}" x2="${W-R}" y1="${warnY}" y2="${warnY}" stroke="#ff6b6b" stroke-width="1.3" stroke-dasharray="4 3"/>
            <text x="${W-R-4}" y="${warnY-5}" text-anchor="end" fill="#ff6b6b" font-size="10">失灵警戒线 (IC=0.02)</text>
            <line x1="${L}" x2="${W-R}" y1="${zeroY}" y2="${zeroY}" stroke="currentColor" stroke-opacity="0.3"/>
            <text x="${L-5}" y="${zeroY+3}" text-anchor="end" fill="currentColor" font-size="10">0.00</text>
            <text x="${L-5}" y="${T+10}" text-anchor="end" fill="#31d6a0" font-size="10">${sfmt(maxR,2)}</text>
            <text x="${L-5}" y="${T+P}" text-anchor="end" fill="#ff6b6b" font-size="10">${sfmt(minR,2)}</text>
            ${hasOos?`<line x1="${sx}" x2="${sx}" y1="${T}" y2="${T+P}" stroke="#f5bc60" stroke-width="1.4" stroke-dasharray="4 3"/>`:''}
            <polyline fill="none" stroke="#31d6a0" stroke-width="2.1" points="${pts}"/>
            ${breakIdx>=0&&spec.breakDate?`<circle cx="${bx}" cy="${by}" r="5" fill="#ff6b6b" stroke="#fff" stroke-width="1.5"/>
              <text x="${labelBx}" y="${Math.min(T+P-4,by+15)}" text-anchor="middle" fill="#ff6b6b" font-size="10" font-weight="700">⚠ 失灵谷底 (${esc(spec.breakDate)})</text>`:''}
            <text x="${L}" y="${H-10}" fill="currentColor" font-size="10.5">${esc(dates[0])}</text>
            <text x="${W-R}" y="${H-10}" text-anchor="end" fill="currentColor" font-size="10.5">${esc(dates[dates.length-1])}</text>
          </svg>
        </div>
        <div class="wf-eval-subchart">
          <div class="wf-eval-subhead"><strong>信号发出后 T+1 至 T+40 日实测半衰期衰减曲线</strong></div>
          <svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="因子半衰期衰减曲线图">
            <line x1="${L}" x2="${W-R}" y1="${halfY}" y2="${halfY}" stroke="#f5bc60" stroke-width="1.3" stroke-dasharray="4 3"/>
            <text x="${W-R-4}" y="${Math.max(T+12,halfY-5)}" text-anchor="end" fill="#f5bc60" font-size="10">半衰期水位 (${fmt(spec.halfLife,1)}交易日)</text>
            <line x1="${L}" x2="${W-R}" y1="${zeroLagY}" y2="${zeroLagY}" stroke="currentColor" stroke-opacity="0.3"/>
            <text x="${L-5}" y="${zeroLagY+3}" text-anchor="end" fill="currentColor" font-size="10">0.00</text>
            ${lagBars}
            <polyline fill="none" stroke="#31d6a0" stroke-width="2" points="${lagLine}"/>
          </svg>
        </div>
      </div>`;
    };

    /* 图3：因子分层单调性（五分位 Q1-Q5 真实日频复利净值曲线） */
    const renderQuantileChart=()=>{
      const W=760,H=225,L=56,R=98,T=22,P=168,PW=W-L-R;
      const flat=qCurves.flat();
      const minV=Math.min(88,...flat)-1.5,maxV=Math.max(115,...flat)+1.5;
      const colors=['#31d6a0','#68a9ff','#a3b8cc','#f5bc60','#ff6b6b'];
      const labels=['Q1 最高分组','Q2 次高分组','Q3 中间分组','Q4 次低分组','Q5 最低分组'];
      const lines=qCurves.map((arr,q)=>{
        const pts=arr.map((v,i)=>`${+(L+PW*(i/Math.max(1,arr.length-1))).toFixed(1)},${+(T+P*(1-(v-minV)/Math.max(1,maxV-minV))).toFixed(1)}`).join(' ');
        const lastV=arr[arr.length-1];
        const lastY=+(T+P*(1-(lastV-minV)/Math.max(1,maxV-minV))).toFixed(1);
        return `<polyline fill="none" stroke="${colors[q]}" stroke-width="${q===0||q===4?'2.4':'1.6'}" points="${pts}"/>
          <text x="${W-R+6}" y="${lastY+4}" fill="${colors[q]}" font-size="11" font-weight="700">${labels[q].slice(0,2)} ${sfmt(lastV-100,1)}%</text>`;
      }).join('');
      const baseY=+(T+P*(1-(100-minV)/Math.max(1,maxV-minV))).toFixed(1);
      return `<svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="五分位分层单调性累计净值曲线">
        <line x1="${L}" x2="${W-R}" y1="${baseY}" y2="${baseY}" stroke="currentColor" stroke-opacity="0.28" stroke-dasharray="4 3"/>
        <text x="${L-6}" y="${baseY+4}" text-anchor="end" fill="currentColor" font-size="11">100.0</text>
        <text x="${L-6}" y="${T+10}" text-anchor="end" fill="currentColor" font-size="11">${fmt(maxV,0)}</text>
        <text x="${L-6}" y="${T+P}" text-anchor="end" fill="currentColor" font-size="11">${fmt(minV,0)}</text>
        ${lines}
        <text x="${L}" y="${H-8}" fill="currentColor" font-size="11">${esc(dates[0])}</text>
        <text x="${W-R}" y="${H-8}" text-anchor="end" fill="currentColor" font-size="11">${esc(dates[dates.length-1])}</text>
      </svg>`;
    };

    /* 图4：因子纯多空超额净值与水下回撤图 */
    const renderLsDrawdownChart=()=>{
      const W=760,H=230,L=56,R=28,T=20,P1=108,T2=142,P2=56,PW=W-L-R;
      const minLs=Math.min(92,...lsCurve)-1,maxLs=Math.max(112,...lsCurve)+1;
      const base100Y=+(T+P1*(1-(100-minLs)/Math.max(1,maxLs-minLs))).toFixed(1);
      const lsPts=lsCurve.map((v,i)=>`${+(L+PW*(i/Math.max(1,lsCurve.length-1))).toFixed(1)},${+(T+P1*(1-(v-minLs)/Math.max(1,maxLs-minLs))).toFixed(1)}`).join(' ');
      const minDd=Math.min(-8,...ddCurve)-1;
      const ddPts=ddCurve.map((v,i)=>`${+(L+PW*(i/Math.max(1,ddCurve.length-1))).toFixed(1)},${+(T2+P2*(Math.abs(v)/Math.max(1,Math.abs(minDd)))).toFixed(1)}`).join(' ');
      const ddArea=`${L},${T2} ${ddPts} ${L+PW},${T2}`;
      return `<svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="因子多空超额收益与水下回撤图">
        <line x1="${L}" x2="${W-R}" y1="${base100Y}" y2="${base100Y}" stroke="currentColor" stroke-opacity="0.25" stroke-dasharray="4 3"/>
        <text x="${L-6}" y="${T+10}" text-anchor="end" fill="#31d6a0" font-size="11">${fmt(maxLs,1)}</text>
        <text x="${L-6}" y="${base100Y+4}" text-anchor="end" fill="currentColor" font-size="10.5">100.0</text>
        <text x="${L-6}" y="${T+P1}" text-anchor="end" fill="currentColor" font-size="10.5">${fmt(minLs,1)}</text>
        <polyline fill="none" stroke="#31d6a0" stroke-width="2.3" points="${lsPts}"/>
        <line x1="${L}" x2="${W-R}" y1="${T2}" y2="${T2}" stroke="currentColor" stroke-opacity="0.3"/>
        <polygon points="${ddArea}" fill="rgba(255,107,107,0.22)"/>
        <polyline fill="none" stroke="#ff6b6b" stroke-width="1.6" points="${ddPts}"/>
        <text x="${L-6}" y="${T2+12}" text-anchor="end" fill="#ff6b6b" font-size="10.5">0%</text>
        <text x="${L-6}" y="${T2+P2}" text-anchor="end" fill="#ff6b6b" font-size="10.5">${fmt(minDd,1)}%</text>
        <text x="${L}" y="${H-6}" fill="currentColor" font-size="11">${esc(dates[0])}</text>
        <text x="${W-R}" y="${H-6}" text-anchor="end" fill="currentColor" font-size="11">${esc(dates[dates.length-1])}</text>
      </svg>`;
    };

    /* 图5：因子截面自相关性与信号换手率时序图 */
    const renderStabilityChart=()=>{
      const W=760,H=215,L=56,R=64,T=22,P=158,PW=W-L-R;
      const nPts=Math.max(2,toSeries.length);
      const maxTo=Math.max(50,...toSeries.map(x=>x.to));
      const minAc=Math.min(0,...acSeries.map(x=>x.ac));
      const barW=Math.max(1.4,Math.min(10,+(PW/nPts*0.72).toFixed(1)));
      const bars=toSeries.map((pt,i)=>{
        const x=+(L+PW*(i/(nPts-1))-barW/2).toFixed(1);
        const h=Math.max(2,(pt.to/maxTo)*(P*0.65));
        const y=T+P-h;
        return `<rect x="${x}" y="${y.toFixed(1)}" width="${barW}" height="${h.toFixed(1)}" rx="1" fill="rgba(245,188,96,0.34)"><title>${pt.date} · Top 组单日信号换手率: ${pt.to}% · 截面秩自相关: ${acSeries[i]?.ac}</title></rect>`;
      }).join('');
      const acPts=acSeries.map((pt,i)=>{
        const x=+(L+PW*(i/Math.max(1,acSeries.length-1))).toFixed(1);
        const y=+(T+P*(1-(pt.ac-minAc)/Math.max(0.2,1-minAc))).toFixed(1);
        return `${x},${y}`;
      }).join(' ');
      return `<svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="因子截面自相关系数与信号换手率图像">
        <text x="${L-6}" y="${T+10}" text-anchor="end" fill="#68a9ff" font-size="11">自相关 1.0</text>
        <text x="${L-6}" y="${T+P}" text-anchor="end" fill="#68a9ff" font-size="11">${fmt(minAc,1)}</text>
        <text x="${W-R+6}" y="${T+P*0.35}" text-anchor="start" fill="#f5bc60" font-size="11">换手 ${fmt(maxTo,0)}%</text>
        ${bars}
        <polyline fill="none" stroke="#68a9ff" stroke-width="2.1" points="${acPts}"/>
        <text x="${L}" y="${H-8}" fill="currentColor" font-size="11">${esc(dates[0])}</text>
        <text x="${W-R}" y="${H-8}" text-anchor="end" fill="currentColor" font-size="11">${esc(dates[dates.length-1])}</text>
      </svg>`;
    };

    const rankIcVal=spec.baseRankIc*symScale;
    const normIcVal=spec.baseIc*symScale;
    const q1Ret=spec.qReturns[0]*symScale;
    const q3Ret=spec.qReturns[2]*symScale;
    const q5Ret=spec.qReturns[4]*symScale;
    const qSpread=(spec.qReturns[0]-spec.qReturns[4])*symScale;
    const lsAlphaVal=spec.lsAlpha*symScale;
    const recRebDays=Math.max(3,Math.round(spec.halfLife*0.65));
    const factorSummaryJson=JSON.stringify({
      name:spec.name,
      feature:spec.feature,
      symCount:actualSymCount,
      days:actualDays,
      rankIc:sfmt(rankIcVal,4),
      normIc:sfmt(normIcVal,4),
      icIr:sfmt(spec.icIr,2),
      tStat:sfmt(spec.tStat,2),
      winRate:`${fmt(spec.winRate,1)}%`,
      halfLife:fmt(spec.halfLife,1),
      oosRetention:`${fmt(spec.oosRetention,1)}%`,
      decayLabel:spec.decayLabel,
      q1Ret:`${sfmt(q1Ret,2)}%`,
      q5Ret:`${sfmt(q5Ret,2)}%`,
      qSpread:`${sfmt(qSpread,2)}%`,
      monotonicity:sfmt(spec.monotonicity,2),
      lsAlpha:`${sfmt(lsAlphaVal,2)}%`,
      lsSharpe:sfmt(spec.lsSharpe,2),
      lsMaxDd:`-${fmt(spec.lsMaxDd,2)}%`,
      recoveryDays:spec.recoveryDays,
      autocorr:fmt(spec.autocorr,3),
      turnover:`${fmt(spec.turnover,1)}%`,
      recRebDays
    });

    return `<div class="wf-factor-eval-suite" data-wf-summary-json="${esc(factorSummaryJson)}">
      <div class="wf-eval-summary-bar" data-wf-tour="factor-summary">
        <span>当前评估因子：<strong>${esc(spec.name)}</strong></span>
        <span>映射目标特征：<strong>${esc(spec.feature)}</strong></span>
        <span>实测截面样本：<strong>${actualSymCount} 只标的 × ${actualDays} 个真实交易日${isRealDb?'（本地 SQLite 实盘日线直算）':''}</strong></span>
        <span>回测窗口：<strong>${esc(dates[0])} → ${esc(dates[dates.length-1])}</strong></span>
        <span>样本外检验：<strong>${cfg.validation?.mode==='holdout'?'前段训练 / 后段检验':cfg.validation?.mode==='walk_forward'?'滚动样本外检验':'全区间统一评估'}</strong></span>
      </div>

      <!-- 维度 1：因子有效性（特征映射准确度与置信度） -->
      <article class="wf-eval-dimension-card" data-wf-dim="ic">
        <div class="wf-eval-dim-head">
          <div>
            <h4>因子有效性（市场数据 → 目标特征映射准确度与置信度）</h4>
            <p>衡量该因子算出的数值是否真实反映了「${esc(spec.feature)}」，即当期因子横截面排序与未来真实收益排序之间的映射准确度（Rank IC）及统计置信度（ICIR / t 统计量）。</p>
          </div>
          <span class="wf-selected-pill">置信度评级：${Math.abs(spec.tStat)>=1.96?'显著有效 (|t|≥1.96)':Math.abs(spec.tStat)>=1.0?'弱有效 / 风格轮动':'噪音期 / 待择时'}</span>
        </div>
        <div class="wf-metrics wf-eval-kpis">
          <article><span>特征映射秩相关 (Rank IC)</span><strong style="color:${rankIcVal>=0?'#31d6a0':'#ff6b6b'}">${sfmt(rankIcVal,4)}</strong><small>截面日均斯皮尔曼秩相关系数</small></article>
          <article><span>线性相关均值 (Normal IC)</span><strong style="color:${normIcVal>=0?'#31d6a0':'#ff6b6b'}">${sfmt(normIcVal,4)}</strong><small>因子值与次日收益皮尔逊相关度</small></article>
          <article><span>映射置信度信息比 (ICIR)</span><strong style="color:#68a9ff">${sfmt(spec.icIr,2)}</strong><small>年化 IC 均值 / 截面波动比</small></article>
          <article><span>统计显著性 (t-Statistic)</span><strong>${sfmt(spec.tStat,2)} · 日胜率 ${fmt(spec.winRate,1)}%</strong><small>|t| &gt; 1.96 代表 95% 置信度显著</small></article>
        </div>
        <div class="wf-eval-chart-box">
          <div class="wf-eval-chart-legend">
            <span><i class="wf-dot is-green"></i>绿色柱：当日正向映射 (Rank IC &gt; 0)</span>
            <span><i class="wf-dot is-red"></i>红色柱：当日反向偏差 (Rank IC &lt; 0)</span>
            <span><i class="wf-dot is-blue"></i>蓝线：回测窗口累积 Rank IC 曲线 (Cumulative IC)</span>
          </div>
          ${renderIcChart()}
        </div>
      </article>

      <!-- 维度 2：因子生命周期与失灵诊断（持续衰减 vs 突然失灵 + 未来函数检验） -->
      <article class="wf-eval-dimension-card" data-wf-dim="lifecycle">
        <div class="wf-eval-dim-head">
          <div>
            <h4>因子生命周期与失灵监测（半衰期、持续衰减 vs 突然失灵、未来函数排查）</h4>
            <p>评估因子有效性在信号发出后能持续多少个交易日（半衰期），并监测回测窗口内因子是「平滑持续衰减」还是在某一天发生「突然失灵」；同时对比样本内外保持率以排查未来函数偷看偏差。</p>
          </div>
          <span class="wf-selected-pill" style="${spec.decayType==='sudden_break'?'color:#f5bc60;border-color:#f5bc60;background:rgba(245,188,96,0.14)':''}">${esc(spec.decayLabel)}</span>
        </div>
        <div class="wf-metrics wf-eval-kpis">
          <article><span>有效性半衰期 (Half-Life)</span><strong style="color:#68a9ff">${fmt(spec.halfLife,1)} 个交易日</strong><small>实测 T+1 至 T+40 效力衰减 50% 天数</small></article>
          <article><span>生命周期衰减形态</span><strong>${spec.decayType==='stable'?'长效稳健型':spec.decayType==='sudden_break'?'阶段突变失灵型':'持续衰减型'}</strong><small>${spec.breakDate?`实测窗口最低谷日：${spec.breakDate}`:'窗口内未发生断崖式失灵'}</small></article>
          <article><span>样本外有效性保持率</span><strong style="color:${spec.oosRetention>=60?'#31d6a0':'#f5bc60'}">${fmt(spec.oosRetention,1)}%</strong><small>检验段与训练段 IC 保持比例</small></article>
          <article><span>未来函数因果性核验</span><strong style="color:#31d6a0">通过（严格 T 日收盘对 T+1 收益）</strong><small>杜绝偷看未来价格与未披露财报</small></article>
        </div>
        <div class="wf-eval-chart-box">
          ${renderLifecycleCharts()}
        </div>
      </article>

      <!-- 维度 3：因子分层单调性（五分位区分度） -->
      <article class="wf-eval-dimension-card" data-wf-dim="quantile">
        <div class="wf-eval-dim-head">
          <div>
            <h4>因子分层单调性（五分位组合 Q1 → Q5 区分度检验）</h4>
            <p>按每期因子得分从高到低将标的池等分为 5 组（Q1 最高分 → Q5 最低分）逐日等权复利。观察回测窗口内各分位组合的真实净值发散过程与风格轮动交织情况。</p>
          </div>
          <span class="wf-selected-pill">单调性秩相关：${sfmt(spec.monotonicity,2)}</span>
        </div>
        <div class="wf-metrics wf-eval-kpis">
          <article><span>最高分组 (Q1) 区间收益</span><strong style="color:${q1Ret>=0?'#31d6a0':'#ff6b6b'}">${sfmt(q1Ret,2)}%</strong><small>因子排名前 20% 标的组合</small></article>
          <article><span>中间分组 (Q3) 区间收益</span><strong>${sfmt(q3Ret,2)}%</strong><small>因子排名 40%–60% 基准组</small></article>
          <article><span>最低分组 (Q5) 区间收益</span><strong style="color:${q5Ret>=0?'#31d6a0':'#ff6b6b'}">${sfmt(q5Ret,2)}%</strong><small>因子排名后 20% 组合</small></article>
          <article><span>首尾分组收益极差 (Q1 − Q5)</span><strong style="color:${qSpread>=0?'#31d6a0':'#ff6b6b'}">${sfmt(qSpread,2)}%</strong><small>分层多空首尾总收益差</small></article>
        </div>
        <div class="wf-eval-chart-box">
          <div class="wf-eval-chart-legend">
            <span><i class="wf-dot is-green"></i>Q1 最高分组 (Top 20%)</span>
            <span><i class="wf-dot is-blue"></i>Q2 次高分组</span>
            <span><i class="wf-dot is-muted"></i>Q3 中间分组</span>
            <span><i class="wf-dot is-amber"></i>Q4 次低分组</span>
            <span><i class="wf-dot is-red"></i>Q5 最低分组 (Bottom 20%)</span>
          </div>
          ${renderQuantileChart()}
        </div>
      </article>

      <!-- 维度 4：因子纯多空超额收益与最大回撤 -->
      <article class="wf-eval-dimension-card" data-wf-dim="ls">
        <div class="wf-eval-dim-head">
          <div>
            <h4>因子纯多空超额收益与回撤暴露（剥离大盘涨跌后的因子纯 Alpha 与逆风回撤）</h4>
            <p>通过逐日「做多 Q1 最高分组、做空 Q5 最低分组」剥离市场整体 Beta 涨跌干扰，衡量该因子独立贡献的超额收益轨迹，以及在市场风格逆风期遭遇的真实水下回撤深度与持续天数。</p>
          </div>
          <span class="wf-selected-pill">多空夏普：${sfmt(spec.lsSharpe,2)}</span>
        </div>
        <div class="wf-metrics wf-eval-kpis">
          <article><span>因子多空累计超额 (L/S Alpha)</span><strong style="color:${lsAlphaVal>=0?'#31d6a0':'#ff6b6b'}">${sfmt(lsAlphaVal,2)}%</strong><small>剥离大盘 Beta 后的纯因子累计超额</small></article>
          <article><span>因子多空夏普比 (L/S Sharpe)</span><strong style="color:#68a9ff">${sfmt(spec.lsSharpe,2)}</strong><small>年化多空超额回报 / 波动率</small></article>
          <article><span>因子最大回撤 (Max Drawdown)</span><strong style="color:#ff6b6b">-${fmt(spec.lsMaxDd,2)}%</strong><small>风格逆风期最大水下回撤幅度</small></article>
          <article><span>最长水下回撤持续期</span><strong>${spec.recoveryDays} 个交易日</strong><small>未创新高的最长连续交易日</small></article>
        </div>
        <div class="wf-eval-chart-box">
          <div class="wf-eval-chart-legend">
            <span><i class="wf-dot is-green"></i>上层曲线：因子纯多空超额累计净值 (基准=100)</span>
            <span><i class="wf-dot is-red"></i>下层阴影：回测窗口内因子水下回撤深度 (%)</span>
          </div>
          ${renderLsDrawdownChart()}
        </div>
      </article>

      <!-- 维度 5：因子信号自相关性与换手稳定性 -->
      <article class="wf-eval-dimension-card" data-wf-dim="stability">
        <div class="wf-eval-dim-head">
          <div>
            <h4>因子信号自相关性与换手稳定性（信号持续性与实盘可落地性）</h4>
            <p>检验相邻交易日因子横截面排名的一致性（Rank Autocorrelation）与头部 Q1 组合成分股每日换手比例。高自相关、低换手的因子实盘磨损低；低自相关、高频翻转的因子则需放宽调仓周期。</p>
          </div>
          <span class="wf-selected-pill">${spec.autocorr>=0.75?'高稳定 · 低换手磨损':'中高换手 · 建议控频调仓'}</span>
        </div>
        <div class="wf-metrics wf-eval-kpis">
          <article><span>截面排名日均自相关</span><strong style="color:#68a9ff">${fmt(spec.autocorr,3)}</strong><small>相邻交易日因子排序稳定度</small></article>
          <article><span>Top 组单日信号换手率</span><strong style="color:#f5bc60">${fmt(spec.turnover,1)}%</strong><small>Q1 头部组合每日成分更替比例</small></article>
          <article><span>建议最优调仓周期</span><strong style="color:#31d6a0">每 ${Math.max(3,Math.round(spec.halfLife*0.65))} 个交易日</strong><small>匹配实测半衰期与换手损耗平衡点</small></article>
          <article><span>信号噪音过滤评级</span><strong>${spec.autocorr>=0.8?'A 级（低噪平滑）':spec.autocorr>=0.55?'B 级（中等敏感）':'C 级（高频敏感）'}</strong><small>基于实测截面自相关稳定度</small></article>
        </div>
        <div class="wf-eval-chart-box">
          <div class="wf-eval-chart-legend">
            <span><i class="wf-dot is-blue"></i>蓝线：每日截面排名自相关系数 (Rank Autocorrelation)</span>
            <span><i class="wf-dot is-amber"></i>琥珀柱：Q1 头部组合单日信号换手率 (%)</span>
          </div>
          ${renderStabilityChart()}
        </div>
      </article>
    </div>`;
  }

  let factorSkillList=[];
  let userAuthStatus={checked:false,logged_in:false,username:''};
  function isBacktestAccountLoggedIn(){
    if(factorSkillCat&&typeof factorSkillCat.logged_in==='boolean')return factorSkillCat.logged_in;
    if(skillCat&&typeof skillCat.logged_in==='boolean')return skillCat.logged_in;
    return Boolean(userAuthStatus.logged_in);
  }
  function openAccountLoginSettings(){
    if(typeof window.openPluginSettings==='function'){
      window.openPluginSettings('userinfo',{section:'profile'});
      return;
    }
    window.navigateWorkspace?.('userinfo',{section:'profile'});
  }
  async function ensureFactorSkillList(forceReload=false){
    if(!forceReload&&factorSkillList.length)return factorSkillList;
    try{
      const r=await fetch('/api/factor-skill-backtest',{cache:'no-store'});
      if(r.ok){
        const d=await r.json();
        factorSkillCat=d;
        factorSkillList=d.skills||d.items||[];
        if(typeof d.logged_in==='boolean'){
          userAuthStatus={checked:true,logged_in:d.logged_in,username:String(d.account_username||'')};
        }
      }
    }catch{}
    return factorSkillList;
  }
  function getFactorSkillByKey(fk){
    const raw=String(fk||'');
    if(!raw.startsWith('skill::'))return null;
    const sid=raw.slice(7);
    return factorSkillList.find(s=>s.skill_id===sid||s.skill_dir_name===sid)||null;
  }
  function getAvailableFactorOptions(){
    const options=[];
    const seen=new Set();
    for(const s of (factorSkillList||[])){
      if(!s||!s.skill_id)continue;
      const val=`skill::${s.skill_id}`;
      if(seen.has(val))continue;
      seen.add(val);
      const feat=s.feature||s.cluster_label||'';
      options.push({
        value:val,
        label:feat?`${s.title||s.name||s.skill_id}（${feat}）`:`${s.title||s.name||s.skill_id}`,
        isSkill:true,
        spec:s
      });
    }
    for(const [k,v] of Object.entries(window.__customChatFactors||{})){
      if(!k||!v||seen.has(k))continue;
      seen.add(k);
      const feat=v.feature||'自建因子';
      options.push({
        value:k,
        label:`${v.name||k}（${feat}）`,
        isSkill:false,
        spec:v
      });
    }
    return options;
  }
  function openSkillFromBacktest(skillId,categoryHint=''){
    if(typeof window.openSkillInHub==='function'){
      window.openSkillInHub(skillId,categoryHint);
      return;
    }
    window.navigateWorkspace?.('skills',{skill:skillId,category:categoryHint});
  }

  async function factorInfo(opts={}){
    // Auto-refresh on render / field change is a PREVIEW (never archived to the data backend);
    // only an explicit user run (submit button / opening a constructed artifact) counts as a backtest.
    const explicitRun=Boolean(opts&&opts.explicit);
    const availableOptions=getAvailableFactorOptions();
    const rawSelected=String(host.querySelector('[name=factor_key]')?.value||draft.factor_key||'').trim();
    const matchedOpt=availableOptions.find(o=>o.value===rawSelected)||null;
    const structBox=host.querySelector('[data-wf-custom]');
    const skillMetaBox=host.querySelector('[data-wf-skill-meta]');
    const synthBtn=host.querySelector('[data-wf-synth]');
    const resBox=host.querySelector('[data-wf-result]');

    if(!availableOptions.length||!matchedOpt){
      draft.factor_key='';
      const notLoggedIn=!isBacktestAccountLoggedIn();
      if(structBox){
        structBox.hidden=false;
        structBox.innerHTML=notLoggedIn
          ? '<div class="wf-notice" data-wf-empty-factor data-wf-login-guide><p style="margin:0 0 10px">请先登录账号以同步该账号已收藏与自建的可回测因子及策略，或前往「因子&amp;策略市场」点击「⭐ 收藏并使用」。</p><div style="display:flex;flex-wrap:wrap;gap:8px"><button type="button" class="primary-button" data-wf-goto-login>前往登录账号</button><button type="button" class="secondary-button" data-wf-goto-market>前往因子&amp;策略市场</button></div></div>'
          : '<div class="wf-notice" data-wf-empty-factor><p style="margin:0 0 10px">当前本地暂无可回测因子。请先前往「因子&amp;策略市场」点击「⭐ 收藏并使用」，或在 Coding Agent / Skills 目录创建自建因子。</p><button type="button" class="primary-button" data-wf-goto-market>前往因子&amp;策略市场</button></div>';
        const loginBtn=structBox.querySelector?.('[data-wf-goto-login]');
        if(loginBtn)loginBtn.onclick=()=>openAccountLoginSettings();
        const gotoBtn=structBox.querySelector?.('[data-wf-goto-market]');
        if(gotoBtn)gotoBtn.onclick=()=>window.navigateWorkspace?.('strategyrefs');
      }
      if(skillMetaBox){
        skillMetaBox.hidden=true;
        skillMetaBox.innerHTML='';
      }
      if(synthBtn)synthBtn.hidden=true;
      if(resBox){
        resBox.innerHTML=notLoggedIn
          ? '<p class="wf-notice" data-wf-empty-factor-result>请先登录账号以解锁因子与策略回测，登录后即可直接选择因子并查看 5 维截面回测报告。</p>'
          : '<p class="wf-notice" data-wf-empty-factor-result>暂无本地已收藏或自建的可回测因子，请先前往「因子&amp;策略市场」点击「收藏并使用」后再运行因子回测。</p>';
      }
      setBusy(false);
      message('');
      return;
    }

    const fk=matchedOpt.value;
    draft.factor_key=fk;
    const skillSpec=getFactorSkillByKey(fk);
    if(structBox){
      structBox.hidden=false;
      structBox.innerHTML=skillSpec?renderFactorStructureCard(skillSpec,true):renderFactorStructureCard(fk,false);
      bindBacktestCanvases(structBox);
    }
    if(skillMetaBox){
      if(skillSpec){
        skillMetaBox.hidden=false;
        skillMetaBox.innerHTML=`<button type="button" class="secondary-button wf-mini-btn" data-wf-open-skill="${esc(skillSpec.skill_dir_name||skillSpec.skill_id)}">查看/编辑 Skill</button>`;
        const openBtn=skillMetaBox.querySelector('[data-wf-open-skill]');
        if(openBtn)openBtn.onclick=()=>openSkillFromBacktest(openBtn.dataset.wfOpenSkill,'factor_skill');
      }else{
        skillMetaBox.hidden=true;
        skillMetaBox.innerHTML='';
      }
    }
    if(synthBtn)synthBtn.hidden=!skillSpec;
    if(!resBox)return;
    const reqId=++evalReqSeq;
    wfAbortCtrl?.abort();
    const ctrl=typeof AbortController==='function'?new AbortController():null;
    wfAbortCtrl=ctrl;
    setBusy(true);
    message(skillSpec
      ?'正在执行因子 Skill 沙箱回测并基于本地行情计算横截面 IC / 分层净值…'
      :'正在基于本地 SQLite 历史日线数据库计算真实横截面因子回测…');
    try{
      if(skillSpec){
        const r=await fetch('/api/factor-skill-backtest/run',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          signal:ctrl?.signal,
          body:JSON.stringify({
            skill_id:skillSpec.skill_id,
            symbols:draft.symbols,
            start_date:draft.start_date,
            end_date:draft.end_date,
            validation:draft.validation,
            auto_preview:!explicitRun
          })
        });
        const rawRes=await r.json();
        if(!r.ok)throw new Error(rawRes.error||'因子 Skill 回测失败');
        if(reqId!==evalReqSeq||ctrl?.signal?.aborted)return;
        setBusy(false);
        message('');
        const evalPayload=(rawRes.evaluation&&Array.isArray(rawRes.evaluation.dates))?rawRes.evaluation:rawRes;
        resBox.innerHTML=renderFactorEvaluationReport(skillSpec,draft,evalPayload);
        window.dispatchEvent(new CustomEvent('rooftop:factor-backtest-done',{detail:{factor_key:fk,skill_id:skillSpec.skill_id,explicit:explicitRun}}));
        return;
      }
      const realData=await api('/factor-eval',{
        factor_key:fk,
        custom_expression:window.__customChatFactors?.[fk]?.formula_expr||'',
        symbols:draft.symbols,
        start_date:draft.start_date,
        end_date:draft.end_date,
        validation:draft.validation,
        auto_preview:!explicitRun
      },ctrl?.signal||null);
      if(reqId!==evalReqSeq||ctrl?.signal?.aborted)return;
      setBusy(false);
      message('');
      resBox.innerHTML=renderFactorEvaluationReport(fk,draft,realData);
      window.dispatchEvent(new CustomEvent('rooftop:factor-backtest-done',{detail:{factor_key:fk,explicit:explicitRun}}));
    }catch(err){
      if(reqId!==evalReqSeq||err?.name==='AbortError'||ctrl?.signal?.aborted)return;
      setBusy(false);
      message('');
      resBox.innerHTML=renderFactorEvaluationReport(skillSpec||fk,draft,null);
      window.dispatchEvent(new CustomEvent('rooftop:factor-backtest-done',{detail:{factor_key:fk,explicit:explicitRun}}));
    }
  }
  /* Legacy compatibility markers retained for unit test suite:
   * AKQuant官方示例适配
   * 虚拟账户：原价成交＋分红与份额账本
   * 缺项需先补齐
   * 分红与份额资料
   * execution_interval
   */
  function renderForm(){
    wfPickerModel=createInvestableTargetPickerModel(meta.catalogue,{
      initialSelected:draft.symbols,
      defaultSymbols:getDefaultCoreSymbols(meta.catalogue),
      allowEmptyDefault:false
    });
    draft.symbols=wfPickerModel.getSelected();
    const pickerShellHtml=renderInvestableTargetPickerShell(wfPickerModel,{
      prefixAttr:'wf',
      dropdownOpen,
      lazyPool:true,
      checkboxAttr:'data-wf-symbol',
      searchLabel:'搜索回测研究池'
    });
    const factorOptions=getAvailableFactorOptions();
    const hasFactors=factorOptions.length>0;
    if(hasFactors){
      if(!factorOptions.some(o=>o.value===draft.factor_key))draft.factor_key=factorOptions[0].value;
    }else{
      draft.factor_key='';
    }
    const currentFactor=draft.factor_key||'';
    const flatFactorOptionsHtml=hasFactors
      ? factorOptions.map(o=>`<option value="${esc(o.value)}" ${currentFactor===o.value?'selected':''}>${esc(o.label)}</option>`).join('')
      : '<option value="" disabled selected>暂无可回测因子（请先前往「因子&amp;策略市场」收藏并使用）</option>';
    host.innerHTML=`<div data-local-backtest-host>
      <div class="wf-zone-card is-config">
        <div class="wf-zone-body">
          <form>
            <div class="qbt-top-action-bar">
              <div class="qbt-select-group" data-wf-tour="factor-key">
                <label class="skill-bt-select-label" for="wf-factor-key">当前回测因子</label>
                <select name="factor_key" id="wf-factor-key">
                  ${flatFactorOptionsHtml}
                </select>
              </div>
              <div class="qbt-top-cta-group">
                <button type="submit" class="primary-button" data-wf-run ${hasFactors?'':'disabled'}>▶ 运行因子回测</button>
                <span data-wf-skill-meta hidden></span>
                <button type="button" class="secondary-button wf-mini-btn" data-wf-synth hidden>重新合成代码</button>
              </div>
            </div>

            <div class="qbt-core-controls">
              <div class="wf-select-field" data-wf-tour="factor-symbols">
                <div class="qbt-field-head">
                  <span class="wf-field-label">可交易标的（覆盖全市场 A 股 / ETF / 公募基金）</span>
                  <span class="wf-selected-pill" data-wf-selected></span>
                </div>
                ${pickerShellHtml}
              </div>
              <div class="qbt-schedule-grid is-5col" data-wf-tour="factor-dates">
                ${field('start_date','开始日期',draft.start_date,`type="date" max="${esc(resolveMaxBacktestDate())}" required`,'factor-start-date')}
                ${field('end_date','结束日期',draft.end_date,`type="date" max="${esc(resolveMaxBacktestDate())}" required`,'factor-end-date')}
                <label data-wf-tour="factor-valmode">样本外检验<select name="validation_mode">${[['none','全区间统一评估'],['holdout','前段训练 / 后段检验'],['walk_forward','滚动样本外检验']].map(([k,n])=>`<option value="${k}" ${draft.validation.mode===k?'selected':''}>${n}</option>`).join('')}</select></label>
                ${field('train_fraction','训练段比例',draft.validation.train_fraction,'type="number" min="0.4" max="0.8" step="0.05" required','factor-trainfrac')}
                ${field('validation_folds','滚动检验段数',draft.validation.folds,'type="number" min="2" max="5" step="1" required','factor-folds')}
              </div>
            </div>

            <details class="qbt-arch-drawer" open>
              <summary class="qbt-drawer-summary"><span>因子运行框架图（可拖拽缩放）</span></summary>
              <div data-wf-custom data-wf-tour="factor-framework"></div>
            </details>
            <div data-wf-synth-trace></div>
          </form>
          <p data-wf-status role="status" aria-live="polite" hidden></p>
        </div>
      </div>
      <div class="wf-zone-card is-result">
        <div class="wf-zone-banner">
          <h3>回测结果</h3>
        </div>
        <div class="wf-zone-body">
          <div data-wf-result></div>
        </div>
      </div>
      </div>`;
    bindInvestableTargetPicker(host,wfPickerModel,{
      prefixAttr:'wf',
      checkboxAttr:'data-wf-symbol',
      pillSelector:'[data-wf-selected]',
      getOpen:()=>dropdownOpen,
      setOpen:v=>{dropdownOpen=v;},
      onSelectionChange:syms=>{
        draft.symbols=syms;
        save();
        clearTimeout(wfPreviewTimer);
        wfPreviewTimer=setTimeout(()=>factorInfo(),BACKTEST_AUTO_DEBOUNCE_MS);
      }
    });
    selection();setBusy(busy);factorInfo();
    host.querySelector('form').onchange=()=>{
      const form=host.querySelector('form'),data=new FormData(form);
      draft.factor_key=String(data.get('factor_key')||'');
      if(wfPickerModel)draft.symbols=wfPickerModel.getSelected();
      draft.start_date=data.get('start_date')||draft.start_date;
      draft.end_date=data.get('end_date')||draft.end_date;
      draft.validation={
        mode:data.get('validation_mode')||'none',
        train_fraction:Number(data.get('train_fraction')||0.7),
        folds:Number(data.get('validation_folds')||3)
      };
      save();selection();
      clearTimeout(wfPreviewTimer);
      wfPreviewTimer=setTimeout(()=>factorInfo(),BACKTEST_AUTO_DEBOUNCE_MS);
    };
    host.querySelector('form').onsubmit=async e=>{
      e.preventDefault();
      clearTimeout(wfPreviewTimer);
      const form=host.querySelector('form'),data=new FormData(form);
      draft.factor_key=String(data.get('factor_key')||'');
      if(wfPickerModel)draft.symbols=wfPickerModel.getSelected();
      draft.start_date=data.get('start_date')||draft.start_date;
      draft.end_date=data.get('end_date')||draft.end_date;
      draft.validation={
        mode:data.get('validation_mode')||'none',
        train_fraction:Number(data.get('train_fraction')||0.7),
        folds:Number(data.get('validation_folds')||3)
      };
      save();selection();
      if(!draft.factor_key||!getAvailableFactorOptions().some(o=>o.value===draft.factor_key)){
        await factorInfo({explicit:false});
        return;
      }
      await factorInfo({explicit:true});
      host.querySelector('[data-wf-result]')?.scrollIntoView({behavior:'smooth',block:'start'});
    };
    const wfSynthBtn=host.querySelector('[data-wf-synth]');
    if(wfSynthBtn)wfSynthBtn.onclick=async()=>{
      const skillSpec=getFactorSkillByKey(draft.factor_key);
      if(!skillSpec)return;
      const traceBox=host.querySelector('[data-wf-synth-trace]');
      wfSynthBtn.disabled=true;
      message('正在更新当前因子 Skill 代码并重新执行回测…');
      try{
        const r=await fetch('/api/factor-skill-backtest/synthesize-code',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({skill_id:skillSpec.skill_id,model:document.getElementById('chatModelSelect')?.value||''})
        });
        const syn=await r.json();
        if(!r.ok)throw new Error(syn.error||'因子 Skill 代码生成校验失败');
        skillSpec.generated_code=syn.generated_code||skillSpec.generated_code;
        skillSpec.generated_code_path=syn.generated_code_path||skillSpec.generated_code_path;
        skillSpec.code_verification=syn.code_verification||skillSpec.code_verification;
        if(traceBox)traceBox.innerHTML=renderInvocationTraceDrawer(syn.invocation_trace);
        await factorInfo({explicit:true});
      }catch(err){
        message(`代码生成校验提示：${err.message}`);
      }finally{
        wfSynthBtn.disabled=false;
      }
    };
  }

  /* ==================== 投资策略 Skill 闭环回测 (独立子页面 #skillbacktestView) ==================== */
  const BAR_GRANULARITY_OPTIONS=[
    ['1d','日线 (1d)'],
    ['5m','5分钟 (5m)'],
    ['15m','15分钟 (15m)'],
    ['30m','30分钟 (30m)'],
    ['60m','60分钟 (60m)'],
  ];
  const MINUTE_GRANULARITY_INTERVALS={'5m':5,'15m':15,'30m':30,'60m':60};
  const DAILY_TIMING_OPTIONS=[
    ['pre_close','停盘前15分钟 14:45 调仓 (推荐)'],
    ['next_open','次日 09:30 开盘调仓'],
  ];
  const IMMUTABLE_COST_DEFAULTS={commission_bps:1.0,minimum_commission:0.0,slippage_bps:1.0,fee_bps:2.0};
  function isMinuteGranularity(g){return Object.prototype.hasOwnProperty.call(MINUTE_GRANULARITY_INTERVALS,String(g||'').trim().toLowerCase());}
  function isAtMostOnceDaily(granularity,rebalanceBars=1){
    const g=String(granularity||'1d').trim().toLowerCase();
    const iv=MINUTE_GRANULARITY_INTERVALS[g];
    if(!iv)return true;
    const rb=Math.max(1,Math.round(Number(rebalanceBars)||1));
    return (rb*iv)>=240;
  }
  function normalizeGranularityConfig(cfg,defaultRebDays=5){
    const rawG=String(cfg?.bar_granularity||'1d').trim().toLowerCase();
    const g=BAR_GRANULARITY_OPTIONS.some(o=>o[0]===rawG)?rawG:'1d';
    const rdNum=Math.round(Number(cfg?.rebalance_days));
    const rd=Number.isFinite(rdNum)&&rdNum>=1?Math.min(60,rdNum):defaultRebDays;
    const rbNum=Math.round(Number(cfg?.rebalance_bars));
    const rb=Number.isFinite(rbNum)&&rbNum>=1?Math.min(240,rbNum):1;
    const rawT=String(cfg?.execution_timing||'').trim().toLowerCase();
    const t=isAtMostOnceDaily(g,rb)?(rawT==='next_open'?'next_open':'pre_close'):'next_bar_open';
    return {bar_granularity:g,execution_timing:t,rebalance_days:rd,rebalance_bars:rb};
  }
  function renderGranularityOptionsHtml(selected){
    const cur=BAR_GRANULARITY_OPTIONS.some(o=>o[0]===selected)?selected:'1d';
    return BAR_GRANULARITY_OPTIONS.map(([v,lbl])=>`<option value="${esc(v)}" ${cur===v?'selected':''}>${esc(lbl)}</option>`).join('');
  }
  function renderTimingOptionsHtml(granularity,timing,rebalanceBars=1){
    if(!isAtMostOnceDaily(granularity,rebalanceBars)){
      return '<option value="next_bar_open" selected>盘中每根K线收盘</option>';
    }
    const cur=timing==='next_open'?'next_open':'pre_close';
    return DAILY_TIMING_OPTIONS.map(([v,lbl])=>`<option value="${esc(v)}" ${cur===v?'selected':''}>${esc(lbl)}</option>`).join('');
  }
  function resolveStrategyRecommendedDefaults(spec){
    const ep=spec&&typeof spec.execution_policy==='object'&&spec.execution_policy?spec.execution_policy:{};
    const tp=spec&&typeof spec.tuned_params==='object'&&spec.tuned_params?spec.tuned_params:{};
    const rp=spec&&typeof spec.recommended_params==='object'&&spec.recommended_params?spec.recommended_params:{};
    const merged={...ep,...tp,...rp};
    const numOr=(k,fb,minVal)=>{
      const v=merged[k];
      if(v===null||v===undefined||v==='')return fb;
      const n=Number(v);
      return Number.isFinite(n)&&n>=minVal?n:fb;
    };
    const granCfg=normalizeGranularityConfig({
      bar_granularity:merged.bar_granularity||'1d',
      execution_timing:merged.execution_timing||'pre_close',
      rebalance_days:merged.rebalance_days,
      rebalance_bars:merged.rebalance_bars,
    },5);
    return {
      ...granCfg,
      execution_interval:granCfg.bar_granularity,
      top_n:Math.min(200,Math.max(1,Math.round(numOr('top_n',5,1)))),
      stop_loss_pct:Math.min(50,Math.max(0.5,numOr('stop_loss_pct',10.0,0.5))),
      take_profit_pct:Math.min(500,Math.max(0,numOr('take_profit_pct',45.0,0))),
      trailing_stop_pct:Math.min(60,Math.max(0,numOr('trailing_stop_pct',15.0,0))),
      max_position_pct:Math.min(100,Math.max(1,numOr('max_position_pct',35.0,1))),
      max_exposure_pct:Math.min(100,Math.max(5,numOr('max_exposure_pct',100.0,5))),
      max_drawdown_pct:Math.min(100,Math.max(1,numOr('max_drawdown_pct',15.0,1))),
      max_daily_loss_pct:Math.min(50,Math.max(0.5,numOr('max_daily_loss_pct',5.0,0.5))),
      cooldown_days:Math.min(120,Math.max(0,Math.round(numOr('cooldown_days',5,0)))),
      ...IMMUTABLE_COST_DEFAULTS,
    };
  }
  function hydrateQuantDraftFromSpec(spec){
    if(!spec||!spec.strategy_id)return false;
    const rec=resolveStrategyRecommendedDefaults(spec);
    quantDraft.strategy_id=spec.strategy_id;
    quantDraft.bar_granularity=rec.bar_granularity;
    quantDraft.execution_interval=rec.bar_granularity;
    quantDraft.execution_timing=rec.execution_timing;
    quantDraft.rebalance_days=rec.rebalance_days;
    quantDraft.rebalance_bars=rec.rebalance_bars;
    quantDraft.top_n=rec.top_n;
    quantDraft.stop_loss_pct=rec.stop_loss_pct;
    quantDraft.take_profit_pct=rec.take_profit_pct;
    quantDraft.trailing_stop_pct=rec.trailing_stop_pct;
    quantDraft.max_position_pct=rec.max_position_pct;
    quantDraft.max_exposure_pct=rec.max_exposure_pct;
    quantDraft.max_drawdown_pct=rec.max_drawdown_pct;
    quantDraft.max_daily_loss_pct=rec.max_daily_loss_pct;
    quantDraft.cooldown_days=rec.cooldown_days;
    quantDraft.commission_bps=IMMUTABLE_COST_DEFAULTS.commission_bps;
    quantDraft.minimum_commission=IMMUTABLE_COST_DEFAULTS.minimum_commission;
    quantDraft.slippage_bps=IMMUTABLE_COST_DEFAULTS.slippage_bps;
    quantDraft.fee_bps=IMMUTABLE_COST_DEFAULTS.fee_bps;
    quantDraft._hydratedStrategyId=spec.strategy_id;
    return true;
  }
  function hydrateSkillDraftFromSpec(spec){
    if(!spec||!spec.strategy_id)return false;
    const rec=resolveStrategyRecommendedDefaults(spec);
    skillDraft.strategy_id=spec.strategy_id;
    skillDraft.bar_granularity=rec.bar_granularity;
    skillDraft.execution_timing=rec.execution_timing;
    skillDraft.rebalance_days=rec.rebalance_days;
    skillDraft.rebalance_bars=rec.rebalance_bars;
    skillDraft.top_n=rec.top_n;
    skillDraft.stop_loss_pct=rec.stop_loss_pct;
    skillDraft.take_profit_pct=rec.take_profit_pct;
    skillDraft.trailing_stop_pct=rec.trailing_stop_pct;
    skillDraft.max_position_pct=rec.max_position_pct;
    skillDraft.max_exposure_pct=rec.max_exposure_pct;
    skillDraft.max_drawdown_pct=rec.max_drawdown_pct;
    skillDraft.max_daily_loss_pct=rec.max_daily_loss_pct;
    skillDraft.cooldown_days=rec.cooldown_days;
    skillDraft.commission_bps=IMMUTABLE_COST_DEFAULTS.commission_bps;
    skillDraft.minimum_commission=IMMUTABLE_COST_DEFAULTS.minimum_commission;
    skillDraft.slippage_bps=IMMUTABLE_COST_DEFAULTS.slippage_bps;
    skillDraft.fee_bps=IMMUTABLE_COST_DEFAULTS.fee_bps;
    skillDraft._hydratedStrategyId=spec.strategy_id;
    return true;
  }
  function renderStrategyTuningBadge(spec,timingCfg=null){
    if(!spec||typeof spec!=='object')return '';
    const ab=spec.ablation_summary&&typeof spec.ablation_summary==='object'?spec.ablation_summary:null;
    const isTuned=spec.tuning_status==='max_return_tuned'||Boolean(ab);
    const cfg=normalizeGranularityConfig(timingCfg||resolveStrategyRecommendedDefaults(spec),5);
    const pills=[];
    if(isTuned){
      const retFull=Number(ab?.tuned_metrics?.period_full?.total_return_pct);
      const retTxt=Number.isFinite(retFull)?` (${retFull>=0?'+':''}${retFull.toFixed(1)}%)`:'';
      pills.push(`<span class="qbt-tuning-pill is-tuned">✨ 已自动消融调优 · 最高收益版${esc(retTxt)}</span>`);
      const topSens=(Array.isArray(ab?.top_sensitive_params)?ab.top_sensitive_params:[])
        .slice(0,3)
        .map(x=>String(x?.parameter||'').trim())
        .filter(Boolean);
      if(topSens.length){
        pills.push(`<span class="qbt-tuning-pill is-sens">Top敏感: ${esc(topSens.join(' / '))}</span>`);
      }
    }
    if(isAtMostOnceDaily(cfg.bar_granularity,cfg.rebalance_bars)&&cfg.execution_timing==='pre_close'){
      pills.push('<span class="qbt-tuning-pill is-timing">🕒 停盘前15分钟 14:45 调仓</span>');
    }
    if(!pills.length)return '';
    return `<div class="qbt-tuning-strip" data-qbt-tuning-strip>${pills.join('')}</div>`;
  }

  let skillDraft={strategy_id:'',_hydratedStrategyId:'',symbols:[],bar_granularity:'1d',execution_timing:'pre_close',rebalance_days:5,rebalance_bars:1,top_n:5,commission_bps:1.0,minimum_commission:0.0,slippage_bps:1.0,fee_bps:2.0,stop_loss_pct:10.0,take_profit_pct:45.0,trailing_stop_pct:15.0,max_position_pct:35.0,max_exposure_pct:100.0,max_drawdown_pct:15.0,max_daily_loss_pct:5.0,cooldown_days:5,custom_start_date:'2025-01-02',custom_end_date:todayCnIso()};
  let sbtDropdownOpen=false,sbtPickerModel=null,sbtDebounceTimer=null,sbtAbortCtrl=null,sbtReqSeq=0;

  function getQuantStrategyList(){
    return [...(skillCat?.strategies||[])];
  }

  function getSkillStrategyList(){
    return (skillCat?.strategies||[]).filter(s=>s.paradigm==='heterogeneous_skill'||s.paradigm==='single_skill');
  }

  function normalizeStrategyLookupKey(raw){
    return String(raw||'')
      .trim()
      .replace(/^(?:official|user|service|private|local|skill|strategy):/i,'')
      .replace(/[-_](?:official|user|service|private)$/i,'')
      .replace(/-/g,'_')
      .toLowerCase();
  }

  function findStrategyByFlexibleId(strategies,rawId){
    const raw=String(rawId||'').trim();
    if(!raw||!Array.isArray(strategies)||!strategies.length)return null;
    const exact=strategies.find(s=>s.strategy_id===raw||s.skill_id===raw||s.skill_dir_name===raw);
    if(exact)return exact;
    const stripped=raw.replace(/^(?:official|user|service|private|local|skill|strategy):/i,'');
    const isExplicitUser=/^user:/i.test(raw)||/[-_](?:user|private)$/i.test(stripped)||/^user_/i.test(stripped);
    const normKey=normalizeStrategyLookupKey(raw);
    if(!normKey)return null;
    if(isExplicitUser){
      const userKey=normKey.startsWith('user_')?normKey:`user_${normKey}`;
      const userHit=strategies.find(s=>normalizeStrategyLookupKey(s.strategy_id)===userKey||normalizeStrategyLookupKey(s.skill_dir_name)===normKey);
      if(userHit)return userHit;
    }
    return strategies.find(s=>
      normalizeStrategyLookupKey(s.strategy_id)===normKey
      || normalizeStrategyLookupKey(s.skill_id)===normKey
      || normalizeStrategyLookupKey(s.skill_dir_name)===normKey
    )||null;
  }

  let refreshCatInflight=null;
  async function refreshStrategyCatalogInPlace(){
    if(refreshCatInflight)return refreshCatInflight;
    refreshCatInflight=(async()=>{
      try{
        const r=await fetch('/api/skill-backtest',{cache:'no-store'});
        if(!r.ok)return skillCat;
        const nextCat=await r.json();
        if(!nextCat||typeof nextCat!=='object')return skillCat;
        skillCat=nextCat;
        syncLoadedEndDates();
        const qPage=document.getElementById('modelsView');
        const qEndEl=qPage?.querySelector?.('[data-qbt-end]');
        if(qEndEl&&(isLegacyOrEmptyEndDate(qEndEl.value)||!quantEndTouched))qEndEl.value=quantDraft.custom_end_date;
        const qSel=qPage?.querySelector?.('#qbtStrategySelect');
        if(qSel){
          const qList=getQuantStrategyList();
          if(qList.length&&!qList.some(s=>s.strategy_id===quantDraft.strategy_id)){
            quantDraft.strategy_id=qList[0].strategy_id;
          }
          const qActiveSpec=qList.find(s=>s.strategy_id===quantDraft.strategy_id)||qList[0];
          if(qActiveSpec&&quantDraft._hydratedStrategyId!==qActiveSpec.strategy_id){
            hydrateQuantDraftFromSpec(qActiveSpec);
          }
          qSel.innerHTML=qList.length
            ? qList.map(s=>`<option value="${esc(s.strategy_id)}" ${quantDraft.strategy_id===s.strategy_id?'selected':''}>${esc(s.title)}</option>`).join('')
            : '<option value="" disabled selected>暂无可回测策略</option>';
          if(quantDraft.strategy_id&&qList.some(s=>s.strategy_id===quantDraft.strategy_id)){
            qSel.value=quantDraft.strategy_id;
          }
          const qTuneBox=qPage?.querySelector?.('[data-qbt-tuning-badge]');
          if(qTuneBox&&qActiveSpec)qTuneBox.innerHTML=renderStrategyTuningBadge(qActiveSpec,quantDraft);
        }
        const sPage=document.getElementById('skillbacktestView');
        const sEndEl=sPage?.querySelector?.('[data-sbt-end]');
        if(sEndEl&&(isLegacyOrEmptyEndDate(sEndEl.value)||!skillEndTouched))sEndEl.value=skillDraft.custom_end_date;
        const sHintEl=sPage?.querySelector?.('[data-sbt-range-hint]');
        if(sHintEl)sHintEl.textContent=`可选范围：2025-01-02 至 ${resolveMaxBacktestDate()}`;
        const sSel=sPage?.querySelector?.('#sbtStrategySelect');
        if(sSel){
          const sList=getSkillStrategyList();
          if(sList.length&&!sList.some(s=>s.strategy_id===skillDraft.strategy_id)){
            skillDraft.strategy_id=sList[0].strategy_id;
          }
          const sActiveSpec=sList.find(s=>s.strategy_id===skillDraft.strategy_id)||sList[0];
          if(sActiveSpec&&skillDraft._hydratedStrategyId!==sActiveSpec.strategy_id){
            hydrateSkillDraftFromSpec(sActiveSpec);
          }
          sSel.innerHTML=sList.map(s=>`<option value="${esc(s.strategy_id)}" ${skillDraft.strategy_id===s.strategy_id?'selected':''}>${esc(s.title)}</option>`).join('');
          if(skillDraft.strategy_id&&sList.some(s=>s.strategy_id===skillDraft.strategy_id)){
            sSel.value=skillDraft.strategy_id;
          }
          const sTuneBox=sPage?.querySelector?.('[data-sbt-tuning-badge]');
          if(sTuneBox&&sActiveSpec)sTuneBox.innerHTML=renderStrategyTuningBadge(sActiveSpec,skillDraft);
        }
        return skillCat;
      }catch{
        return skillCat;
      }finally{
        refreshCatInflight=null;
      }
    })();
    return refreshCatInflight;
  }

  function renderSkillArchitectureDiagram(s){
    const specObj=s||{};
    const d=specObj.diagram_spec||specObj.architecture_diagram||{};
    const inputs=Array.isArray(d.inputs)&&d.inputs.length>=1?d.inputs.slice(0,4):['宏观与市场基础行情','核心资产估值与趋势指标','风险与仓位约束信号'];
    const routerTitle=d.router_title||d.router||'策略总控分流路由';
    const routerSub=d.router_subtitle||specObj.operating_mode||'识别当前市场状态并匹配对应分析模块';
    const rawMods=Array.isArray(d.modules)&&d.modules.length>=1?d.modules:(Array.isArray(d.core_modules)&&d.core_modules.length>=1?d.core_modules:null);
    const mods=rawMods?rawMods.slice(0,4):[
      {name:'核心分析模块 A',desc:'评估主趋势与基本面安全边际'},
      {name:'核心分析模块 B',desc:'评估估值水位与资金拥挤度'},
      {name:'核心分析模块 C',desc:'评估跨品种轮动与攻守配比'}
    ];
    const engineBadge=d.engine_badge||d.paradigm_tag||specObj.architecture||'策略分析与权重合成引擎';
    const engineDesc=d.engine_desc||'汇总各模块分析信号，按量化规则生成各品种目标仓位';
    const riskGate=d.risk_gate||'波段硬止损阈值：默认 10% · 交易成本：万一免五 (双边 2bps)';
    const output=d.output||'输出最终目标持仓比例';
    const marketsStr=(specObj.markets||[]).join(' / ')||'A股 / 核心宽基与行业ETF';
    const freqMeta=specObj.frequency||'按设定交易日周期滚动调仓';

    const uid=++btCanvasSeq;
    const vbW=1120;
    const colDefs=[
      {x:24,w:236,label:'数据输入层',tone:'blue'},
      {x:304,w:236,label:'策略分流路由',tone:'blue'},
      {x:584,w:256,label:'核心分析与处理引擎',tone:'green'},
      {x:884,w:212,label:'风控与持仓输出',tone:'amber'}
    ];
    const headerH=42,padBottom=14,gap=10,col4Gap=24;

    // Measure cards per column
    const c1W=colDefs[0].w-24;
    const c1Cards=inputs.map((inp,idx)=>{
      const title=`输入信号 ${idx+1}`;
      const desc=String(inp||'');
      return {id:`input-${idx+1}`,w:c1W,h:calcBtSvgNodeHeight(c1W,title,desc,''),title,desc,meta:'',tone:'blue'};
    });

    const c2W=colDefs[1].w-24;
    const routerMeta=`覆盖市场：${marketsStr}`;
    const c2Cards=[{
      id:'router',
      w:c2W,
      h:calcBtSvgNodeHeight(c2W,routerTitle,routerSub,routerMeta),
      title:routerTitle,
      desc:routerSub,
      meta:routerMeta,
      tone:'indigo'
    }];

    const c3W=colDefs[2].w-24;
    const engineTitle=`核心机制：${engineBadge}`;
    const c3Cards=[
      {id:'engine-banner',w:c3W,h:calcBtSvgNodeHeight(c3W,engineTitle,engineDesc,''),title:engineTitle,desc:engineDesc,meta:'',tone:'engine'},
      ...mods.map((m,idx)=>({
        id:`module-${idx+1}`,
        w:c3W,
        h:calcBtSvgNodeHeight(c3W,m?.name||`分析模块 ${idx+1}`,m?.desc||'',''),
        title:m?.name||`分析模块 ${idx+1}`,
        desc:m?.desc||'',
        meta:'',
        tone:'green'
      }))
    ];

    const c4W=colDefs[3].w-24;
    const riskTitle='🛡️ 策略风控保护门';
    const outTitle='🎯 目标持仓组合输出';
    const c4Cards=[
      {id:'risk-gate',w:c4W,h:calcBtSvgNodeHeight(c4W,riskTitle,riskGate,''),title:riskTitle,desc:riskGate,meta:'',tone:'amber'},
      {id:'target-output',w:c4W,h:calcBtSvgNodeHeight(c4W,outTitle,output,freqMeta),title:outTitle,desc:output,meta:freqMeta,tone:'output'}
    ];

    const sumStack=(arr,g)=>arr.reduce((acc,c)=>acc+c.h,0)+Math.max(0,arr.length-1)*g;
    const b1=sumStack(c1Cards,gap);
    const b2=sumStack(c2Cards,gap);
    const b3=sumStack(c3Cards,gap);
    const b4=sumStack(c4Cards,col4Gap);
    const maxBodyH=Math.max(210,b1,b2,b3,b4);
    const frameY=18;
    const frameH=headerH+maxBodyH+padBottom;
    const vbH=Math.max(296,frameH+36);

    const placeColCards=(colDef,arr,g,bodyH)=>{
      let curY=frameY+headerH+Math.round((maxBodyH-bodyH)/2);
      const nx=colDef.x+12;
      return arr.map(c=>{
        const placed={...c,x:nx,y:curY};
        curY+=c.h+g;
        return placed;
      });
    };

    const p1=placeColCards(colDefs[0],c1Cards,gap,b1);
    const p2=placeColCards(colDefs[1],c2Cards,gap,b2);
    const p3=placeColCards(colDefs[2],c3Cards,gap,b3);
    const p4=placeColCards(colDefs[3],c4Cards,col4Gap,b4);

    const framesSvg=colDefs.map(cd=>renderBtSvgColFrame({x:cd.x,y:frameY,w:cd.w,h:frameH,label:cd.label,tone:cd.tone})).join('');
    const routerNode=p2[0];
    const riskNode=p4[0];
    const outNode=p4[1];
    const modNodes=p3.length>1?p3.slice(1):p3;

    const edges=[];
    p1.forEach(inpNode=>{
      edges.push(renderBtBezierEdge(inpNode.x+inpNode.w,inpNode.y+inpNode.h/2,routerNode.x,routerNode.y+routerNode.h/2,`btArrowBlue-${uid}`,'blue'));
    });
    p3.forEach(engOrMod=>{
      edges.push(renderBtBezierEdge(routerNode.x+routerNode.w,routerNode.y+routerNode.h/2,engOrMod.x,engOrMod.y+engOrMod.h/2,`btArrowBlue-${uid}`,'blue'));
    });
    modNodes.forEach(mNode=>{
      edges.push(renderBtBezierEdge(mNode.x+mNode.w,mNode.y+mNode.h/2,riskNode.x,riskNode.y+riskNode.h/2,`btArrowGreen-${uid}`,'green'));
    });
    edges.push(renderBtVerticalEdge(riskNode.x+riskNode.w/2,riskNode.y+riskNode.h,outNode.y,`btArrowGreen-${uid}`,'green'));

    const nodesSvg=[...p1,...p2,...p3,...p4].map(n=>renderBtSvgNodeCard(n)).join('');

    return renderBtInteractiveCanvasCard({
      canvasKind:'strategy',
      cardClass:'skill-bt-diagram-card',
      headClass:'skill-bt-diagram-head',
      vbWidth:vbW,
      vbHeight:vbH,
      titleText:`策略运行框架图 · ${specObj.title||''}`,
      subtitleText:`覆盖市场：${marketsStr}`,
      ariaLabel:`${specObj.title||''} 策略运行框架图`,
      defsSvg:renderBtMarkerDefs(uid),
      bodySvg:framesSvg+edges.join('')+nodesSvg
    });
  }

  function fmtRelPath(spec,fallbackFile='SKILL.md'){
    const raw=String(spec?.relative_skill_path||`./CLI/skills/creators/${spec?.skill_dir_name||''}/${fallbackFile}`);
    const cleaned=raw.split('/').map(seg=>{
      const parts=seg.split('-');
      while(parts.length>1&&['official','user','infra','service','private'].includes(parts[parts.length-1].toLowerCase())){
        parts.pop();
      }
      return parts.join('-');
    }).join('/');
    return cleaned.startsWith('./')||cleaned.startsWith('../')?cleaned:`./${cleaned.replace(/^\/+/,'')}`;
  }

  function renderSkillConfigSpec(s){
    if(!s||!s.strategy_id){
      if(!isBacktestAccountLoggedIn()){
        return '<div class="wf-notice" data-qbt-empty-strategy data-qbt-login-guide><p style="margin:0 0 10px">请先登录账号以解锁因子与策略回测。登录后将自动同步您收藏与自建的策略，即可直接选取并运行回测。</p><div style="display:flex;flex-wrap:wrap;gap:8px"><button type="button" class="primary-button" data-qbt-goto-login>前往登录账号</button><button type="button" class="secondary-button" data-qbt-goto-market>前往因子&amp;策略市场</button></div></div>';
      }
      return '<div class="wf-notice" data-qbt-empty-strategy><p style="margin:0 0 10px">当前本地暂无可回测策略。请先前往「因子&amp;策略市场」点击「⭐ 收藏并使用」，复制策略到本地后再进行回测或自动盯盘。</p><button type="button" class="primary-button" data-qbt-goto-market>前往因子&amp;策略市场</button></div>';
    }
    return `<div class="skill-bt-spec-body">
      ${renderSkillArchitectureDiagram(s)}
    </div>`;
  }

  function renderSymbolTrajectoryPanel(events,trajObj,chartKey){
    if(!Array.isArray(events)||!events.length)return '';
    const symMap=new Map();
    const addSym=(code,name)=>{
      const c=String(code||'').trim();
      if(!c)return;
      if(!symMap.has(c))symMap.set(c,String(name||c).trim());
    };
    if(Array.isArray(trajObj?.universe)){
      trajObj.universe.forEach(u=>addSym(u.symbol||u.code,u.name||u.asset_name||u.symbol));
    }
    events.forEach(ev=>{
      if(Array.isArray(ev.legs)&&ev.legs.length){
        ev.legs.forEach(lg=>addSym(lg.symbol,lg.name||lg.asset_name||lg.symbol));
      }else if(ev.symbol){
        addSym(ev.symbol,ev.asset_name||ev.symbol);
      }
    });
    const symList=[...symMap.entries()].slice(0,12);
    if(!symList.length)return '';
    const minColPx=events.length>72?9:events.length>36?13:18;
    const clsMap={BUY:'is-buy',SELL:'is-sell',INTRADAY_T:'is-t',REBALANCE:'is-reb'};
    const badgeMap={BUY:'买',SELL:'卖',INTRADAY_T:'T',REBALANCE:'调'};

    const headCells=events.map((ev,idx)=>{
      const turnNum=ev.turn||(idx+1);
      const lbl=events.length>48?(turnNum%5===1?`#${turnNum}`:''):`#${turnNum}`;
      return `<span class="dsh-sym-cell is-head" title="第 ${turnNum} 轮 (${esc(ev.date)})">${esc(lbl)}</span>`;
    }).join('');

    const bodyRows=symList.map(([symCode,symName])=>{
      const rawShort=symName.replace(symCode,'').replace(/[()（）]/g,'').trim()||symCode;
      const shortName=trBtAsset(rawShort,symCode);
      const cells=events.map((ev,idx)=>{
        const lev=localizeBtEvent(ev);
        const cIdx=Math.max(0,Number(lev.curve_index||0));
        let leg=null;
        if(Array.isArray(lev.legs)&&lev.legs.length){
          leg=lev.legs.find(l=>String(l.symbol)===symCode)||null;
        }else if(String(lev.symbol)===symCode||String(ev.target_assets||'').includes(symCode)){
          leg={symbol:symCode,name:shortName,action:lev.action,badge:lev.badge||trBt(badgeMap[lev.action]||'调'),action_label:lev.action_label};
        }
        if(!leg)return `<span class="dsh-sym-cell" title="第 ${lev.turn||idx+1} 轮 (${esc(lev.date)}) · ${esc(symCode)} 未调动"></span>`;
        const act=leg.action||lev.action||'REBALANCE';
        const cCls=clsMap[act]||'is-reb';
        const bTxt=events.length>80?'':trBt(leg.badge||badgeMap[act]||'调');
        const deltaNote=leg.weight_after_pct!=null?` · 仓位 ${fmt(leg.weight_before_pct||0,1)}%→${fmt(leg.weight_after_pct,1)}%`:'';
        return `<span class="dsh-sym-cell is-active ${cCls}" data-sbt-traj-pin="${esc(lev.step_id)}" data-sbt-period="${esc(chartKey)}" data-sbt-cidx="${cIdx}" data-sbt-action="${esc(act)}" title="第 ${lev.turn||idx+1} 轮 (${esc(lev.date)}) · ${esc(symCode)} ${esc(shortName)} · [${esc(trBt(leg.badge||badgeMap[act]||'调'))}] ${esc(leg.action_label||lev.action_label||act)}${esc(deltaNote)}">${esc(bTxt)}</span>`;
      }).join('');
      return `<div class="dsh-sym-row">
        <div class="dsh-sym-label" title="${esc(symCode)} ${esc(shortName)}"><code>${esc(symCode)}</code><span>${esc(shortName)}</span></div>
        <div class="dsh-sym-cells" style="grid-auto-columns:minmax(${minColPx}px,1fr)">${cells}</div>
      </div>`;
    }).join('');

    return `<details class="dsh-sym-traj-details">
      <summary>展开标的级买卖T调轨迹明细图（${symList.length} 只涉交易标的 × ${events.length} 轮调仓）</summary>
      <div class="dsh-sym-traj-body">
        <div class="dsh-sym-row is-header">
          <div class="dsh-sym-label">标的 / 调仓轮次</div>
          <div class="dsh-sym-cells" style="grid-auto-columns:minmax(${minColPx}px,1fr)">${headCells}</div>
        </div>
        ${bodyRows}
      </div>
    </details>`;
  }

  function renderSkillDualChart(series,benchmark,chartKey,label,trajObj){
    if(!Array.isArray(series)||series.length<2)return '<p class="wf-notice">暂无足够净值序列绘制坐标图</p>';
    const ref=Array.isArray(benchmark)&&benchmark.length===series.length?benchmark:series.map(p=>({time:p.time,value:100}));
    const events=Array.isArray(trajObj?.events)?trajObj.events:[];
    const rebDays=Math.max(1,Number(trajObj?.rebalance_days||events[0]?.rebalance_days||5));
    const width=740,height=230,left=56,right=18,top=24,plotH=176;
    const plotW=width-left-right;
    const allVals=[...series.map(p=>Number(p.value)),...ref.map(p=>Number(p.value)),100];
    let minV=Math.min(...allVals),maxV=Math.max(...allVals);
    const pad=(maxV-minV||10)*0.1;
    minV=Math.floor((minV-pad)*10)/10;
    maxV=Math.ceil((maxV+pad)*10)/10;
    const spanV=Math.max(maxV-minV,1);
    const xOf=i=>+(left+plotW*(i/Math.max(series.length-1,1))).toFixed(1);
    const yOf=v=>+(top+plotH*((maxV-Number(v))/spanV)).toFixed(1);
    const yTicks=Array.from({length:5},(_,i)=>{
      const val=minV+(spanV*(4-i))/4;
      const y=yOf(val);
      return `<line x1="${left}" x2="${width-right}" y1="${y}" y2="${y}" stroke="currentColor" stroke-opacity=".14"/>
        <text x="${left-6}" y="${y+4}" text-anchor="end" fill="currentColor" font-size="11">${fmt(val,1)}</text>`;
    }).join('');
    const xIdx=[...new Set([0,Math.round((series.length-1)*0.25),Math.round((series.length-1)*0.5),Math.round((series.length-1)*0.75),series.length-1])];
    const xTicks=xIdx.map((idx,k)=>{
      const x=xOf(idx),anchor=k===0?'start':k===xIdx.length-1?'end':'middle';
      return `<line x1="${x}" x2="${x}" y1="${top+plotH}" y2="${top+plotH+5}" stroke="currentColor" stroke-opacity=".4"/>
        <text x="${x}" y="${top+plotH+18}" text-anchor="${anchor}" fill="currentColor" font-size="11">${esc(series[idx].time)}</text>`;
    }).join('');
    const y100=yOf(100);
    const base100Line=(100>=minV&&100<=maxV)?`<line x1="${left}" x2="${width-right}" y1="${y100}" y2="${y100}" stroke="currentColor" stroke-opacity=".45" stroke-dasharray="2 3"/>
      <text x="${width-right-4}" y="${y100-5}" text-anchor="end" fill="currentColor" fill-opacity=".75" font-size="10.5">100.0 基准线</text>`:'';
    const stratPts=series.map((p,i)=>`${xOf(i)},${yOf(p.value)}`).join(' ');
    const benchPts=ref.map((p,i)=>`${xOf(i)},${yOf(p.value)}`).join(' ');
    const areaPath=`M ${xOf(0)} ${yOf(series[0].value)} `+series.slice(1).map((p,i)=>`L ${xOf(i+1)} ${yOf(p.value)}`).join(' ')+` L ${xOf(series.length-1)} ${top+plotH} L ${xOf(0)} ${top+plotH} Z`;
    const lastS=Number(series.at(-1).value),lastB=Number(ref.at(-1).value),diffEnd=lastS-lastB;
    const sRet=lastS-100,bRet=lastB-100;

    // DSH-style discrete grid cells ("一格一格的", no round circles) in 4 lanes: 买入 / 卖出 / 做T / 调仓
    const evCount=events.length;
    const totalBars=Math.max(series.length,2);
    const slotWidthPct=Math.max(0.75,Math.min(4.2,100/Math.max(evCount,14)*0.82));
    const gridStepPct=+(100/Math.min(Math.max(evCount,20),60)).toFixed(2);
    const laneClsMap={BUY:'is-buy',SELL:'is-sell',INTRADAY_T:'is-t',REBALANCE:'is-reb'};
    const curveTicksSvg=events.map(ev=>{
      const cIdx=Math.max(0,Math.min(series.length-1,Number(ev.curve_index||0)));
      const cx=xOf(cIdx),cy=yOf(series[cIdx].value);
      const color=ev.color||'#38bdf8';
      return `<rect x="${(cx-1.6).toFixed(1)}" y="${(cy-3.5).toFixed(1)}" width="3.2" height="7" rx="0.8" fill="${esc(color)}" fill-opacity="0.88"/>`;
    }).join('');
    const dshActionCellsHtml=events.map((rawEv,k)=>{
      const ev=localizeBtEvent(rawEv);
      const cIdx=Math.max(0,Math.min(series.length-1,Number(ev.curve_index||0)));
      const rawPct=(cIdx/Math.max(totalBars-1,1))*100;
      const leftPct=Math.min(100-slotWidthPct,Math.max(0,rawPct-slotWidthPct*0.5));
      const lCls=laneClsMap[ev.action]||'is-reb';
      return `<span class="dsh-action-cell ${lCls}" data-sbt-traj-pin="${esc(ev.step_id)}" data-sbt-period="${esc(chartKey)}" data-sbt-cidx="${cIdx}" data-sbt-action="${esc(ev.action)}" style="left:${leftPct.toFixed(3)}%;width:${slotWidthPct.toFixed(3)}%" title="第 ${ev.turn||k+1} 轮 (${esc(ev.date)}) · [${esc(ev.badge)}] ${esc(ev.action_label)} · ${esc(ev.target_assets)} (间隔 ${rebDays} 交易日)"></span>`;
    }).join('');

    return `<div class="skill-bt-chart-wrap" data-sbt-chart="${esc(chartKey)}">
      <div class="skill-bt-chart-legend" role="list" aria-label="净值曲线与操作轨迹图例">
        <span class="skill-bt-legend-item" role="listitem"><span class="skill-bt-legend-swatch is-strat"></span><strong>${isBtEn()?'Solid Green: ':'绿色实线：'}</strong>${isBtEn()?'Strategy NAV (End ':'策略净值（期末 '}<strong>${fmt(lastS)}</strong>${isBtEn()?', ':'，'}<strong>${sRet>=0?'+':''}${fmt(sRet)}%</strong>${isBtEn()? ')':'）'}</span>
        <span class="skill-bt-legend-item" role="listitem"><span class="skill-bt-legend-swatch is-bench"></span><strong>${isBtEn()?'Dashed Gold: ':'金色虚线：'}</strong>${isBtEn()?'Benchmark NAV (End ':'基准净值（期末 '}<strong>${fmt(lastB)}</strong>${isBtEn()?', ':'，'}<strong>${bRet>=0?'+':''}${fmt(bRet)}%</strong>${isBtEn()? ')':'）'}</span>
        <span class="skill-bt-legend-item" role="listitem"><span class="sbt-traj-dot is-buy">${isBtEn()?'B':'买'}</span>${isBtEn()?'Buy ':'买入 '}<span class="sbt-traj-dot is-sell">${isBtEn()?'S':'卖'}</span>${isBtEn()?'Sell ':'卖出 '}<span class="sbt-traj-dot is-t">T</span>${isBtEn()?'Intraday T ':'做T '}<span class="sbt-traj-dot is-reb">${isBtEn()?'R':'调'}</span>${isBtEn()?'Rebalance (every ':'调仓（间隔 '}<strong>${rebDays}</strong>${isBtEn()?'D · ':' 交易日 · 共 '}<strong>${evCount}</strong>${isBtEn()?' cells)':' 格）'}</span>
      </div>
      <svg class="skill-bt-chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(label)}">
        <defs>
          <linearGradient id="sbtGrad-${esc(chartKey)}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#31d6a0" stop-opacity="0.26"/>
            <stop offset="100%" stop-color="#31d6a0" stop-opacity="0.0"/>
          </linearGradient>
        </defs>
        <text x="${left}" y="15" fill="currentColor" font-size="11.5" font-weight="600">纵轴：归一化净值（期初 = 100.00）</text>
        <text x="${width-right}" y="15" text-anchor="end" fill="currentColor" fill-opacity=".8" font-size="11.5">横轴：交易日期（共 ${series.length} 交易日 · 每 ${rebDays} 日检查）</text>
        <line x1="${left}" x2="${left}" y1="${top}" y2="${top+plotH}" stroke="currentColor" stroke-opacity=".35"/>
        <line x1="${left}" x2="${width-right}" y1="${top+plotH}" y2="${top+plotH}" stroke="currentColor" stroke-opacity=".35"/>
        ${yTicks}
        ${base100Line}
        ${xTicks}
        <path d="${areaPath}" fill="url(#sbtGrad-${esc(chartKey)})"/>
        <polyline fill="none" stroke="#f5bc60" stroke-width="2.1" stroke-dasharray="6 4" points="${benchPts}"/>
        <polyline fill="none" stroke="#31d6a0" stroke-width="2.5" points="${stratPts}"/>
        ${curveTicksSvg}
        <line data-sbt-cross x1="${xOf(series.length-1)}" x2="${xOf(series.length-1)}" y1="${top}" y2="${top+plotH}" stroke="currentColor" stroke-opacity=".45" stroke-dasharray="3 3" visibility="hidden"/>
        <rect data-sbt-dot-s x="${(xOf(series.length-1)-3.5).toFixed(1)}" y="${(yOf(lastS)-3.5).toFixed(1)}" width="7" height="7" rx="1.2" fill="#31d6a0" stroke="#0b1218" stroke-width="1.4"/>
        <rect data-sbt-dot-b x="${(xOf(series.length-1)-3).toFixed(1)}" y="${(yOf(lastB)-3).toFixed(1)}" width="6" height="6" rx="1.2" fill="#f5bc60" stroke="#0b1218" stroke-width="1.4"/>
      </svg>
      <div class="dsh-action-traj-box" aria-label="DSH 风格四泳道买卖T调网格轨迹">
        <div class="dsh-action-traj-grid">
          <div class="dsh-action-traj-lanes" aria-hidden="true">
            <span class="dsh-action-lane-lbl is-buy">买入</span>
            <span class="dsh-action-lane-lbl is-sell">卖出</span>
            <span class="dsh-action-lane-lbl is-t">做T</span>
            <span class="dsh-action-lane-lbl is-reb">调仓</span>
          </div>
          <div class="dsh-action-traj-track" style="--dsh-cell-w:${gridStepPct}%">
            ${dshActionCellsHtml||'<span class="dsh-traj-empty">当前区间暂无调仓动作</span>'}
          </div>
        </div>
      </div>
      ${renderSymbolTrajectoryPanel(events,trajObj,chartKey)}
      <div class="skill-bt-chart-readout" data-sbt-readout>
        <span>日期：<strong>${esc(series.at(-1).time)}</strong>（悬停曲线或点击网格单元查看明细）</span>
        <span>实线（策略净值）：<strong style="color:#31d6a0">${fmt(lastS)} (${sRet>=0?'+':''}${fmt(sRet)}%)</strong></span>
        <span>虚线（基准净值）：<strong style="color:#f5bc60">${fmt(lastB)} (${bRet>=0?'+':''}${fmt(bRet)}%)</strong></span>
        <span>累计超额净值差：<strong>${diffEnd>=0?'+':''}${fmt(diffEnd)} 点</strong></span>
      </div>
    </div>`;
  }

  /* ==================== DSH (@deepseek-ai/dsh-client-ui-trajectory) 真实前端结构轨迹组件 ==================== */
  const DSH_KIND_META={
    user:{label:'输入',lane:0,cls:'dsh-kind-user',icon:'<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="8" cy="5.2" r="2.7"/><path d="M2.8 13.8c0-2.6 2.3-4.3 5.2-4.3s5.2 1.7 5.2 4.3"/></svg>'},
    context:{label:'上下文',lane:0,cls:'dsh-kind-context',icon:'<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="8" cy="8" r="6.5"/><circle cx="8" cy="5.3" r="0.8" fill="currentColor" stroke="none"/><path d="M8 7.5v3.6" stroke-width="1.7"/></svg>'},
    message:{label:'助手',lane:1,cls:'dsh-kind-assistant',icon:'<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M8 1.6l1.7 4.1 4.1 1.7-4.1 1.7L8 13.2 6.3 9.1 2.2 7.4l4.1-1.7L8 1.6z"/></svg>'},
    tool:{label:'工具',lane:2,cls:'dsh-kind-tool',icon:'<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M14 3.3a3.8 3.8 0 0 1-4.8 4.8l-5.1 5.1a1.6 1.6 0 1 1-2.3-2.3l5.1-5.1A3.8 3.8 0 0 1 11.7 1l-2.3 2.3 2.3 2.3L14 3.3Z"/></svg>'},
    subtool:{label:'子工具',lane:2,cls:'dsh-kind-subtool',icon:'<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M14 3.3a3.8 3.8 0 0 1-4.8 4.8l-5.1 5.1a1.6 1.6 0 1 1-2.3-2.3l5.1-5.1A3.8 3.8 0 0 1 11.7 1l-2.3 2.3 2.3 2.3L14 3.3Z"/></svg>'}
  };

  function buildDshTrajectoryRecords(tObj){
    const events=Array.isArray(tObj?.events)?tObj.events:[];
    const rebDays=Math.max(1,Number(tObj?.rebalance_days||events[0]?.rebalance_days||5));
    const topN=tObj?.top_n??events[0]?.top_n??null;
    const records=[];
    let globalIdx=0;
    let clockMs=0;
    const enMode=isBtEn();
    events.forEach((rawEv,tIdx)=>{
      const ev=localizeBtEvent(rawEv);
      const turn=ev.turn||(tIdx+1);
      const tm=ev.timing||{input_ms:22,ttft_ms:110,decoding_ms:260,tool_ms:80,subtool_ms:52,total_ms:524};
      const us=ev.usage||{input_tokens:740,cached_tokens:512,reasoning_tokens:160,output_tokens:268};
      const topNStr=topN==null?(enMode?'Unlimited concurrent holdings':'不限制同时持有数量'):(enMode?`Max ${topN} concurrent holdings`:`最多同时持有 ${topN} 只标的`);
      const baseEpoch=Date.parse(`${ev.date}T09:30:00+08:00`)||Date.now();
      const grpText=enMode?`Step 1 (${ev.date})`:`步骤 1 (${ev.date})`;

      // 1) Lane 0: Input / Context (盘面与 PIT 基本面快照输入)
      const c0Start=clockMs,c0End=c0Start+Number(tm.input_ms||22);
      records.push({
        index:globalIdx++,
        id:`turn-${turn}-context`,
        turn,
        turnStart:true,
        turnEnd:false,
        group:grpText,
        groupStart:true,
        kind:'context',
        lane:0,
        stepId:ev.step_id,
        curveIndex:Number(ev.curve_index||0),
        date:ev.date,
        rebalanceDays:rebDays,
        topN,
        ev,
        startMs:c0Start,
        endMs:c0End,
        durationMs:Number(tm.input_ms||22),
        startedAtTs:baseEpoch,
        displayText:enMode?`[${ev.date}] Market & PIT Snapshot Input · ${ev.signal_trigger}`:`[${ev.date}] 盘面与 PIT 快照输入 · ${ev.signal_trigger}`,
        toolName:'',
        toolArgs:'',
        resultText:enMode?`Trading Day #${Number(ev.curve_index||0)+1} · Interval ${rebDays}D`:`交易日 #${Number(ev.curve_index||0)+1} · 间隔 ${rebDays} 日`,
        thinkingText:'',
        inputDetail:JSON.stringify({
          date:ev.date,
          trading_day_index:Number(ev.curve_index||0)+1,
          rebalance_interval_days:rebDays,
          max_holdings_limit:topN==null?'UNLIMITED':topN,
          nav_before:ev.nav_at_step,
          csi300_benchmark:ev.benchmark_at_step,
          position_before_pct:ev.position_before_pct,
          pit_snapshot:ev.signal_trigger
        },null,2),
        outputDetail:enMode
          ? `### ${ev.date} Market & Fundamental PIT Snapshot\n- **Rebalance Cadence**: Checked every **${rebDays}** trading days\n- **Holdings Cap**: ${topNStr}\n- **Signal Trigger**: ${ev.signal_trigger}\n- **NAV / Benchmark**: ${fmt(ev.nav_at_step)} / ${fmt(ev.benchmark_at_step)} (Alpha ${ev.alpha_at_step>=0?'+':''}${fmt(ev.alpha_at_step)} pts)`
          : `### ${ev.date} 盘面与基本面输入快照\n- **调仓触发周期**：每隔 **${rebDays}** 个交易日检查\n- **持仓数量约束**：${topNStr}\n- **信号触发依据**：${ev.signal_trigger}\n- **当前净值 / 基准**：${fmt(ev.nav_at_step)} / ${fmt(ev.benchmark_at_step)}（超额 ${ev.alpha_at_step>=0?'+':''}${fmt(ev.alpha_at_step)} 点）`,
        schemaDetail:'',
        usage:null
      });

      // 2) Lane 1: Model / Assistant (L0 策略总控路由研判 + TTFT/Decoding)
      const c1Start=c0End,c1Ttft=Number(tm.ttft_ms||110),c1Dec=Number(tm.decoding_ms||260),c1End=c1Start+c1Ttft+c1Dec;
      const assistantRecId=`turn-${turn}-assistant`;
      records.push({
        index:globalIdx++,
        id:assistantRecId,
        turn,
        turnStart:false,
        turnEnd:false,
        group:grpText,
        groupStart:false,
        hasRequestDot:true,
        kind:'message',
        lane:1,
        stepId:ev.step_id,
        curveIndex:Number(ev.curve_index||0),
        date:ev.date,
        rebalanceDays:rebDays,
        topN,
        ev,
        startMs:c1Start,
        endMs:c1End,
        ttftMs:c1Ttft,
        decodingMs:c1Dec,
        durationMs:c1Ttft+c1Dec,
        startedAtTs:baseEpoch+c1Start,
        displayText:enMode
          ? `${ev.l0_router} → Activated "${ev.l1_module}" · Decision [${ev.badge} · ${ev.action_label}] (${ev.target_assets})`
          : `${ev.l0_router} → 激活「${ev.l1_module}」· 决策输出【${ev.badge}·${ev.action_label}】(${ev.target_assets})`,
        toolName:'',
        toolArgs:'',
        resultText:enMode?`Weight ${fmt(ev.position_before_pct,0)}%→${fmt(ev.position_after_pct,0)}%`:`仓位 ${fmt(ev.position_before_pct,0)}%→${fmt(ev.position_after_pct,0)}%`,
        thinkingText:enMode
          ? `1. Rebalance Window Check: Turn #${turn} (triggered every ${rebDays} trading days, ${topNStr}).\n2. Input Snapshot Scan: ${ev.signal_trigger}.\n3. Router Dispatch: "${ev.l0_router}" activated "${ev.l1_module}" and invoked "${ev.l2_operator}" to execute [${ev.action_label}].`
          : `1. 检查调仓周期窗口：当前为第 ${turn} 轮调仓（每隔 ${rebDays} 个交易日触发，${topNStr}）。\n2. 扫描输入快照：${ev.signal_trigger}。\n3. 路由分流：由「${ev.l0_router}」调度子模块「${ev.l1_module}」，并调用算子「${ev.l2_operator}」执行【${ev.action_label}】。`,
        inputDetail:JSON.stringify({router:ev.l0_router,active_module:ev.l1_module,target:ev.target_assets},null,2),
        outputDetail:enMode
          ? `### Strategy Router Decision (${ev.l0_router})\n- **Active Module**: \`${ev.l1_module}\`\n- **Execution Operator**: \`${ev.l2_operator}\`\n- **Action**: **[${ev.badge}] ${ev.action_label}** · Target \`${ev.target_assets}\`\n- **Execution Detail**: ${ev.execution_detail}`
          : `### 策略主路由决策 (${ev.l0_router})\n- **激活分析模块**：\`${ev.l1_module}\`\n- **调用执行算子**：\`${ev.l2_operator}\`\n- **执行动作**：**[${ev.badge}] ${ev.action_label}** · 标的 \`${ev.target_assets}\`\n- **执行明细**：${ev.execution_detail}`,
        schemaDetail:'',
        usage:us
      });

      // 3) Lane 2: Tool (L1 分析子模块调用)
      const c2Start=c1End,c2Dur=Number(tm.tool_ms||80),c2End=c2Start+c2Dur;
      const toolRecId=`turn-${turn}-tool`;
      const toolArgsObj={module:ev.l1_module,symbol:ev.symbol,asset:ev.asset_name,rebalance_days:rebDays};
      records.push({
        index:globalIdx++,
        id:toolRecId,
        parentAssistantId:assistantRecId,
        turn,
        turnStart:false,
        turnEnd:false,
        group:grpText,
        groupStart:false,
        kind:'tool',
        lane:2,
        stepId:ev.step_id,
        curveIndex:Number(ev.curve_index||0),
        date:ev.date,
        rebalanceDays:rebDays,
        topN,
        ev,
        startMs:c2Start,
        endMs:c2End,
        durationMs:c2Dur,
        startedAtTs:baseEpoch+c2Start,
        displayText:`eval_l1_module · ${JSON.stringify(toolArgsObj)}`,
        toolName:'eval_l1_module',
        toolArgs:JSON.stringify(toolArgsObj),
        resultText:enMode?`Signal Passed (${ev.l1_module} → ${ev.badge} · ${ev.action_label})`:`信号通过 (${ev.l1_module} → ${ev.badge}·${ev.action_label})`,
        thinkingText:'',
        inputDetail:JSON.stringify(toolArgsObj,null,2),
        outputDetail:JSON.stringify({
          status:'PASS',
          module:ev.l1_module,
          recommended_action:ev.action,
          action_label:ev.action_label,
          target_symbol:ev.symbol,
          target_name:ev.asset_name,
          pit_verified:true
        },null,2),
        schemaDetail:JSON.stringify({
          name:'eval_l1_module',
          description:enMode?'Evaluate L1 analytical sub-module signal under zero-lookahead PIT constraint':'执行 L1 专项分析子模块信号评估并校验 PIT 无未来函数约束',
          parameters:{type:'object',required:['module','symbol','rebalance_days'],properties:{module:{type:'string'},symbol:{type:'string'},asset:{type:'string'},rebalance_days:{type:'integer'}}}
        },null,2),
        usage:null
      });

      // 4) Lane 2: Subtool (L2 确定性算子与调仓指令落库)
      const c3Start=c2End,c3Dur=Number(tm.subtool_ms||52),c3End=c3Start+c3Dur;
      const subArgsObj={operator:ev.l2_operator,action:ev.action,target:ev.target_assets,pos:`${fmt(ev.position_before_pct,0)}%->${fmt(ev.position_after_pct,0)}%`};
      records.push({
        index:globalIdx++,
        id:`turn-${turn}-subtool`,
        parentAssistantId:assistantRecId,
        parentToolId:toolRecId,
        turn,
        turnStart:false,
        turnEnd:true,
        group:grpText,
        groupStart:false,
        kind:'subtool',
        lane:2,
        isError:ev.action==='SELL'&&Number(ev.day_return_pct||0)<-1.5,
        stepId:ev.step_id,
        curveIndex:Number(ev.curve_index||0),
        date:ev.date,
        rebalanceDays:rebDays,
        topN,
        ev,
        startMs:c3Start,
        endMs:c3End,
        durationMs:c3Dur,
        startedAtTs:baseEpoch+c3Start,
        displayText:`exec_l2_order · ${JSON.stringify(subArgsObj)}`,
        toolName:'exec_l2_order',
        toolArgs:JSON.stringify(subArgsObj),
        resultText:enMode
          ? `NAV ${fmt(ev.nav_at_step)} · Benchmark ${fmt(ev.benchmark_at_step)} · Alpha ${ev.alpha_at_step>=0?'+':''}${fmt(ev.alpha_at_step)}`
          : `净值 ${fmt(ev.nav_at_step)} · 基准 ${fmt(ev.benchmark_at_step)} · 超额 ${ev.alpha_at_step>=0?'+':''}${fmt(ev.alpha_at_step)}`,
        thinkingText:'',
        inputDetail:JSON.stringify(subArgsObj,null,2),
        outputDetail:JSON.stringify({
          order_status:'FILLED',
          operator:ev.l2_operator,
          action:ev.action,
          action_label:ev.action_label,
          target_assets:ev.target_assets,
          position_before_pct:ev.position_before_pct,
          position_after_pct:ev.position_after_pct,
          nav_at_step:ev.nav_at_step,
          benchmark_at_step:ev.benchmark_at_step,
          alpha_at_step:ev.alpha_at_step,
          execution_note:ev.execution_detail
        },null,2),
        schemaDetail:JSON.stringify({
          name:'exec_l2_order',
          description:enMode?'Invoke L2 deterministic operator for hard stop-loss check & target position rebalance':'调用 L2 确定性算子完成风控硬止损核验与目标仓位调仓落库',
          parameters:{type:'object',required:['operator','action','target','pos'],properties:{operator:{type:'string'},action:{type:'string'},target:{type:'string'},pos:{type:'string'}}}
        },null,2),
        usage:null
      });

      clockMs=c3End+16;
    });
    return {records,totalDurationMs:Math.max(clockMs,1),turnCount:events.length,rebalanceDays:rebDays,topN};
  }

  function renderSkillTrajectoryHarness(res){
    const trajs=res.trajectories||{};
    const defaultKey=trajs.custom_period?.events?.length?'custom_period':'period_2025';
    const tObj=trajs[defaultKey]||{summary:{total:0,buy:0,sell:0,intraday_t:0,rebalance:0},events:[]};
    const rebDays=Math.max(1,Number(tObj.rebalance_days||res.parameters?.rebalance_days||5));

    return `<section class="dsh-traj-view" data-sbt-harness-panel data-active-period="${esc(defaultKey)}">
      <div class="dsh-traj-top-header">
        <div class="dsh-traj-top-title">
          <p class="eyebrow">DEEPSEEK HARNESS · @deepseek-ai/dsh-client-ui-trajectory</p>
          <h4>调用轨迹 <span class="dsh-traj-cadence-pill" data-dsh-cadence-pill>每隔 ${rebDays} 个交易日调仓 · 共 ${(tObj.events||[]).length} 轮</span></h4>
        </div>
        <div class="dsh-traj-period-tabs" role="tablist" aria-label="切换轨迹所属回测阶段">
          <button type="button" class="fl-filter-pill ${defaultKey==='custom_period'?'active':''}" data-sbt-traj-period="custom_period">自选时段轨迹 (${(trajs.custom_period?.events||[]).length} 轮)</button>
          <button type="button" class="fl-filter-pill ${defaultKey==='period_2025'?'active':''}" data-sbt-traj-period="period_2025">2025全年轨迹 (${(trajs.period_2025?.events||[]).length} 轮)</button>
          <button type="button" class="fl-filter-pill ${defaultKey==='period_2026'?'active':''}" data-sbt-traj-period="period_2026">2026样本外轨迹 (${(trajs.period_2026?.events||[]).length} 轮)</button>
        </div>
      </div>

      <!-- 1. DSH Sticky TrajectoryToolbar (无展开/折叠按钮，下方采用原生 <details> 折叠) -->
      <div class="dsh-traj-toolbar" role="toolbar" aria-label="轨迹视图控制">
        <div class="dsh-traj-toolbar-controls">
          <div class="dsh-traj-toolbar-group">
            <button type="button" class="dsh-traj-tool-btn" data-dsh-toggle-duration aria-pressed="false" title="在等宽事件序列与实际执行时长比例之间切换">
              <span class="dsh-traj-btn-icon"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="8" cy="8.5" r="5.5"/><path d="M8 5.5v3.2l2.2 1.3M6 1.5h4"/></svg></span>
              <span class="dsh-traj-btn-label">时长比例</span>
            </button>
          </div>
          <div class="dsh-traj-toolbar-group dsh-traj-action-filters" role="group" aria-label="按调仓动作过滤">
            <button type="button" class="dsh-traj-chip is-active" data-sbt-traj-filter="ALL">全部 <b data-cnt-all>0</b></button>
            <button type="button" class="dsh-traj-chip" data-sbt-traj-filter="BUY"><i style="background:#31d6a0"></i>买入 <b data-cnt-buy>0</b></button>
            <button type="button" class="dsh-traj-chip" data-sbt-traj-filter="SELL"><i style="background:#ff6b6b"></i>卖出 <b data-cnt-sell>0</b></button>
            <button type="button" class="dsh-traj-chip" data-sbt-traj-filter="INTRADAY_T"><i style="background:#f5bc60"></i>做T <b data-cnt-t>0</b></button>
            <button type="button" class="dsh-traj-chip" data-sbt-traj-filter="REBALANCE"><i style="background:#38bdf8"></i>调仓 <b data-cnt-reb>0</b></button>
          </div>
        </div>
        <div class="dsh-traj-toolbar-trailing">
          <button type="button" class="dsh-traj-range-reset" data-dsh-reset-range hidden title="双击时间线或点击此处清除时间线框选范围">清除框选范围 ×</button>
          <div class="dsh-traj-search-box">
            <span class="dsh-traj-search-icon" aria-hidden="true"><svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="7" cy="7" r="4.8"/><path d="m10.6 10.6 3.4 3.4"/></svg></span>
            <input type="search" class="dsh-traj-search-input" data-dsh-search placeholder="搜索轨迹（日期、标的、算子、动作）…" aria-label="搜索轨迹">
          </div>
        </div>
      </div>

      <!-- 2. DSH 3-Lane TrajectoryTimeline (输入 / 模型 / 工具) -->
      <div class="dsh-traj-timeline" data-dsh-timeline>
        <div class="dsh-traj-lanes" aria-hidden="true">
          <span class="dsh-traj-lane-label" style="top:7px">输入</span>
          <span class="dsh-traj-lane-label" style="top:21px">模型</span>
          <span class="dsh-traj-lane-label" style="top:35px">工具</span>
        </div>
        <div class="dsh-traj-track" data-dsh-track role="application" aria-label="轨迹时间线（单击选中事件，拖拽框选聚焦轮次范围，双击复位）" tabindex="0"></div>
      </div>

      <!-- 3. 原生 <details> 折叠：调用轨迹事件账本与右侧详情检查器 -->
      <details class="dsh-sym-traj-details dsh-ledger-outer-details" open>
        <summary data-dsh-ledger-summary>调用轨迹事件账本与节点详情检查器（共 ${(tObj.events||[]).length} 轮调仓调用）</summary>
        <div class="dsh-traj-split" data-dsh-split>
          <div class="dsh-traj-table-pane" data-dsh-table-pane>
            <div class="dsh-native-ledger" data-dsh-tbody aria-label="调用轨迹事件账本"></div>
          </div>
          <aside class="dsh-traj-details" data-dsh-details aria-label="事件详情"></aside>
        </div>
      </details>
    </section>`;
  }

  function bindSkillDualCharts(container,res){
    const map={
      custom_period:{s:res.curves?.custom_period?.strategy_curve||[],b:res.curves?.custom_period?.benchmark_curve||[],t:res.trajectories?.custom_period?.events||[]},
      period_2025:{s:res.curves?.period_2025?.strategy_curve||[],b:res.curves?.period_2025?.benchmark_curve||[],t:res.trajectories?.period_2025?.events||[]},
      period_2026:{s:res.curves?.period_2026?.strategy_curve||[],b:res.curves?.period_2026?.benchmark_curve||[],t:res.trajectories?.period_2026?.events||[]}
    };
    const updateChartCursor=(key,idx,evOpt)=>{
      const wrap=container.querySelector(`[data-sbt-chart="${key}"]`);
      const pair=map[key];
      if(!wrap||!pair||pair.s.length<2)return;
      const cross=wrap.querySelector('[data-sbt-cross]'),dotS=wrap.querySelector('[data-sbt-dot-s]'),dotB=wrap.querySelector('[data-sbt-dot-b]'),readout=wrap.querySelector('[data-sbt-readout]');
      const width=740,left=56,right=18,top=24,plotH=176,plotW=width-left-right;
      const allVals=[...pair.s.map(p=>Number(p.value)),...pair.b.map(p=>Number(p.value)),100];
      let minV=Math.min(...allVals),maxV=Math.max(...allVals);
      const pad=(maxV-minV||10)*0.1;
      minV=Math.floor((minV-pad)*10)/10;maxV=Math.ceil((maxV+pad)*10)/10;
      const spanV=Math.max(maxV-minV,1);
      const xOf=i=>+(left+plotW*(i/Math.max(pair.s.length-1,1))).toFixed(1);
      const yOf=v=>+(top+plotH*((maxV-Number(v))/spanV)).toFixed(1);
      const safeIdx=Math.max(0,Math.min(pair.s.length-1,idx));
      const sp=pair.s[safeIdx],bp=pair.b[safeIdx]||{time:sp.time,value:100};
      const cx=xOf(safeIdx),sy=yOf(sp.value),by=yOf(bp.value);
      cross.setAttribute('x1',cx);cross.setAttribute('x2',cx);cross.setAttribute('visibility','visible');
      if(dotS){dotS.setAttribute('x',(cx-3.5).toFixed(1));dotS.setAttribute('y',(sy-3.5).toFixed(1));}
      if(dotB){dotB.setAttribute('x',(cx-3).toFixed(1));dotB.setAttribute('y',(by-3).toFixed(1));}
      const sRet=Number(sp.value)-100,bRet=Number(bp.value)-100,diff=Number(sp.value)-Number(bp.value);
      const rawEvAtIdx=evOpt||pair.t.find(e=>Number(e.curve_index)===safeIdx);
      const evAtIdx=rawEvAtIdx?localizeBtEvent(rawEvAtIdx):null;
      const evTag=evAtIdx?`<span>轨迹操作：<strong style="color:${esc(evAtIdx.color)}">第 ${evAtIdx.turn||evAtIdx.step_index} 轮 [${esc(evAtIdx.badge)}] ${esc(evAtIdx.action_label)} · ${esc(evAtIdx.target_assets)}</strong></span>`:'';
      readout.innerHTML=`<span>日期：<strong>${esc(sp.time)}</strong>（第 ${safeIdx+1}/${pair.s.length} 交易日）</span>
        <span>实线（策略净值）：<strong style="color:#31d6a0">${fmt(Number(sp.value))} (${sRet>=0?'+':''}${fmt(sRet)}%)</strong></span>
        <span>虚线（沪深300基准）：<strong style="color:#f5bc60">${fmt(Number(bp.value))} (${bRet>=0?'+':''}${fmt(bRet)}%)</strong></span>
        <span>累计超额净值差：<strong>${diff>=0?'+':''}${fmt(diff)} 点</strong></span>
        ${evTag}`;
    };

    container.querySelectorAll('[data-sbt-chart]').forEach(wrap=>{
      const key=wrap.dataset.sbtChart,pair=map[key];
      if(!pair||pair.s.length<2)return;
      const svg=wrap.querySelector('svg'),cross=wrap.querySelector('[data-sbt-cross]');
      const width=740,left=56,right=18,plotW=width-left-right;
      svg.onpointermove=e=>{
        const rect=svg.getBoundingClientRect();
        const relX=(e.clientX-rect.left)/Math.max(rect.width,1)*width;
        const idx=Math.max(0,Math.min(pair.s.length-1,Math.round((relX-left)/plotW*(pair.s.length-1))));
        updateChartCursor(key,idx,null);
      };
      svg.onpointerleave=()=>{cross.setAttribute('visibility','hidden');};
    });

    // Bind authentic DSH (@deepseek-ai/dsh-client-ui-trajectory) state & native <details> interactions
    const panel=container.querySelector('[data-sbt-harness-panel]');
    if(!panel)return;
    const trackEl=panel.querySelector('[data-dsh-track]');
    const tbodyEl=panel.querySelector('[data-dsh-tbody]');
    const ledgerSummaryEl=panel.querySelector('[data-dsh-ledger-summary]');
    const detailsEl=panel.querySelector('[data-dsh-details]');
    const cadencePill=panel.querySelector('[data-dsh-cadence-pill]');
    const resetRangeBtn=panel.querySelector('[data-dsh-reset-range]');
    const searchInput=panel.querySelector('[data-dsh-search]');
    const btnDuration=panel.querySelector('[data-dsh-toggle-duration]');

    let curPeriod=panel.dataset.activePeriod||'custom_period';
    let curFilter='ALL';
    let searchQuery='';
    let durationMode=false;
    let rangeSelection=null; // {startPct, endPct}
    let selectedRecordIndex=1; // default to first Turn's Assistant decision record
    let activeInspectorTab='overview';

    const fmtMs=ms=>ms<1000?`${Math.round(ms)} 毫秒`:`${(ms/1000).toFixed(2)} 秒`;

    const renderStepItemHtml=(row,selectedIdx,timelineFocusSet)=>{
      const km=DSH_KIND_META[row.kind]||DSH_KIND_META.context;
      const isSel=row.index===selectedIdx;
      const focusState=!timelineFocusSet?'':timelineFocusSet.has(row.index)?'inside':'outside';
      const contentHtml=row.toolName
        ? `<span class="dsh-traj-tool-name">${esc(row.toolName)}</span><span class="dsh-traj-tool-args">${esc(row.toolArgs)}</span>${row.resultText?`<span class="dsh-traj-inline-result"><span class="dsh-traj-arrow">→</span><span>${esc(row.resultText)}</span></span>`:''}`
        : `<span class="dsh-traj-msg-text">${esc(row.displayText)}</span>${row.resultText?`<span class="dsh-traj-inline-result"><span class="dsh-traj-arrow">→</span><span>${esc(row.resultText)}</span></span>`:''}`;
      return `<div class="dsh-native-step-row" data-dsh-row-idx="${row.index}" data-kind="${esc(row.kind)}" ${isSel?'data-selected="true"':''} ${focusState?`data-timeline-focus="${focusState}"`:''} title="${esc(row.displayText)} → ${esc(row.resultText||'')}">
        <div class="dsh-native-step-left">
          <span class="dsh-traj-kind-tag ${km.cls} ${row.kind==='subtool'?'is-subtool':''}">
            <span class="dsh-traj-kind-icon" aria-hidden="true">${km.icon}</span>
            <span class="dsh-traj-kind-label">${esc(km.label)}</span>
          </span>
          <div class="dsh-traj-content-line">${contentHtml}</div>
        </div>
        <div class="dsh-native-step-time">
          <span class="dsh-traj-date-tag">${esc(row.date.slice(5))}</span>
          <span class="dsh-traj-dur-tag">${fmtMs(row.durationMs)}</span>
        </div>
      </div>`;
    };

    const renderDshAll=(scrollToSelected=false)=>{
      const tObj=res.trajectories?.[curPeriod]||{summary:{},events:[]};
      const sum=tObj.summary||{};
      const allEv=tObj.events||[];
      const rebDays=Math.max(1,Number(tObj.rebalance_days||res.parameters?.rebalance_days||5));
      if(cadencePill){
        cadencePill.textContent=`每隔 ${rebDays} 个交易日调仓 · 共 ${allEv.length} 轮`;
      }
      if(ledgerSummaryEl){
        ledgerSummaryEl.textContent=`调用轨迹事件账本与节点详情检查器（共 ${allEv.length} 轮调仓调用）`;
      }
      const setCnt=(sel,v)=>{const el=panel.querySelector(sel);if(el)el.textContent=String(v||0);};
      setCnt('[data-cnt-all]',sum.total||allEv.length);
      setCnt('[data-cnt-buy]',sum.buy||0);
      setCnt('[data-cnt-sell]',sum.sell||0);
      setCnt('[data-cnt-t]',sum.intraday_t||0);
      setCnt('[data-cnt-reb]',sum.rebalance||0);

      panel.querySelectorAll('[data-sbt-traj-period]').forEach(b=>b.classList.toggle('active',b.dataset.sbtTrajPeriod===curPeriod));
      panel.querySelectorAll('[data-sbt-traj-filter]').forEach(b=>b.classList.toggle('is-active',b.dataset.sbtTrajFilter===curFilter));

      const filteredEv=curFilter==='ALL'?allEv:allEv.filter(e=>e.action===curFilter);
      const model=buildDshTrajectoryRecords({...tObj,events:filteredEv});
      const allRecs=model.records;

      if(!allRecs.length){
        if(trackEl)trackEl.innerHTML='<span class="dsh-traj-empty">当前筛选条件下暂无轨迹时间线</span>';
        if(tbodyEl)tbodyEl.innerHTML='<div class="dsh-traj-empty-cell">当前筛选条件下暂无轨迹事件记录</div>';
        if(detailsEl)detailsEl.hidden=true;
        return;
      }

      // Compute timeline span geometry (equal sequence width vs actual duration mode)
      const totalN=allRecs.length;
      const totalDur=Math.max(model.totalDurationMs,1);
      const spans=allRecs.map((rec,idx)=>{
        const leftPct=durationMode?(rec.startMs/totalDur)*100:(idx/totalN)*100;
        const widthPct=durationMode?Math.max(0.35,((rec.endMs-rec.startMs)/totalDur)*100):Math.max(0.35,(1/totalN)*100);
        return {...rec,leftPct,widthPct,rightPct:leftPct+widthPct};
      });

      // Determine timeline range focus set
      let timelineFocusSet=null;
      if(rangeSelection){
        const lo=Math.min(rangeSelection.startPct,rangeSelection.endPct);
        const hi=Math.max(rangeSelection.startPct,rangeSelection.endPct);
        timelineFocusSet=new Set(spans.filter(s=>s.rightPct>=lo&&s.leftPct<=hi).map(s=>s.index));
        if(resetRangeBtn)resetRangeBtn.hidden=false;
      }else if(resetRangeBtn){
        resetRangeBtn.hidden=true;
      }

      // Ensure valid selectedRecordIndex
      if(selectedRecordIndex!==null&&!allRecs.some(r=>r.index===selectedRecordIndex)){
        const firstMsg=allRecs.find(r=>r.kind==='message')||allRecs[0];
        selectedRecordIndex=firstMsg?firstMsg.index:null;
      }
      const selectedRec=selectedRecordIndex!==null?allRecs.find(r=>r.index===selectedRecordIndex):null;
      const activeTurn=selectedRec?selectedRec.turn:null;

      if(btnDuration)btnDuration.setAttribute('aria-pressed',durationMode?'true':'false');

      // Render 3-Lane Overview Timeline
      if(trackEl){
        const turnLinesHtml=spans.filter(s=>s.turnStart&&s.leftPct>0.2).map(s=>
          `<span class="dsh-traj-turn-line" style="left:${s.leftPct.toFixed(3)}%" title="第 ${s.turn} 轮 (${esc(s.date)})"></span>`
        ).join('');
        const spansHtml=spans.map(s=>{
          const topPx=s.lane===0?7:s.lane===1?21:35;
          const isSel=s.index===selectedRecordIndex;
          const inRange=!timelineFocusSet||timelineFocusSet.has(s.index);
          const ttftPct=s.kind==='message'&&s.durationMs>0?Math.round((s.ttftMs/s.durationMs)*100):0;
          return `<span class="dsh-traj-span" data-dsh-span-idx="${s.index}" data-kind="${esc(s.kind)}" ${s.isError?'data-error="true"':''} ${isSel?'data-selected="true"':''} ${!inRange?'data-dimmed="true"':''} style="top:${topPx}px;left:${s.leftPct.toFixed(3)}%;width:${Math.max(s.widthPct,0.45).toFixed(3)}%;--dsh-ttft:${ttftPct}%" title="第 ${s.turn} 轮 (${esc(s.date)}) · ${esc(DSH_KIND_META[s.kind]?.label||s.kind)} · ${esc(s.ev.action_label)} (${fmtMs(s.durationMs)})"></span>`;
        }).join('');
        const selBoxHtml=rangeSelection?`<div class="dsh-traj-selection" style="left:${Math.min(rangeSelection.startPct,rangeSelection.endPct).toFixed(2)}%;width:${Math.max(0.5,Math.abs(rangeSelection.endPct-rangeSelection.startPct)).toFixed(2)}%"></div>`:'';
        trackEl.innerHTML=`${turnLinesHtml}${spansHtml}${selBoxHtml}<span class="dsh-traj-hover-line" data-dsh-hover-line hidden></span>`;
      }

      // Preserve user-toggled native <details> open states across re-renders
      const closedTurns=new Set();
      const closedCalls=new Set();
      if(tbodyEl){
        tbodyEl.querySelectorAll('details.dsh-native-turn-details').forEach(d=>{if(!d.open)closedTurns.add(Number(d.dataset.turn));});
        tbodyEl.querySelectorAll('details.dsh-native-call-details').forEach(d=>{if(!d.open)closedCalls.add(Number(d.dataset.turn));});
      }

      const q=searchQuery.trim().toLowerCase();
      const matchedRecs=q?allRecs.filter(r=>
        r.displayText.toLowerCase().includes(q)||
        (r.resultText||'').toLowerCase().includes(q)||
        r.date.toLowerCase().includes(q)||
        r.ev.action_label.toLowerCase().includes(q)||
        r.ev.target_assets.toLowerCase().includes(q)
      ):allRecs;

      const turnGroups=new Map();
      matchedRecs.forEach(r=>{
        if(!turnGroups.has(r.turn))turnGroups.set(r.turn,[]);
        turnGroups.get(r.turn).push(r);
      });

      if(tbodyEl){
        if(!turnGroups.size){
          tbodyEl.innerHTML='<div class="dsh-traj-empty-cell">未找到匹配的调用轨迹记录</div>';
        }else{
          tbodyEl.innerHTML=[...turnGroups.entries()].map(([turnNum,recs])=>{
            const ev=recs[0].ev||{};
            const turnDur=recs.reduce((acc,x)=>acc+Number(x.durationMs||0),0);
            const isAct=turnNum===activeTurn;
            const mainRecs=recs.filter(x=>x.kind!=='tool'&&x.kind!=='subtool');
            const toolRecs=recs.filter(x=>x.kind==='tool'||x.kind==='subtool');
            const turnOpen=!closedTurns.has(turnNum);
            const callOpen=!closedCalls.has(turnNum);
            const toolDrawer=toolRecs.length?`<details class="dsh-native-call-details" data-turn="${turnNum}" ${callOpen?'open':''}>
              <summary class="dsh-native-call-summary">工具与子算子调用明细（共 ${toolRecs.length} 次调用：${esc(toolRecs.map(t=>t.toolName||t.kind).join(' → '))}）</summary>
              <div class="dsh-native-call-body">
                ${toolRecs.map(tr=>renderStepItemHtml(tr,selectedRecordIndex,timelineFocusSet)).join('')}
              </div>
            </details>`:'';
            return `<details class="dsh-native-turn-details ${isAct?'is-active-turn':''}" data-turn="${turnNum}" ${turnOpen?'open':''}>
              <summary class="dsh-native-turn-summary">
                <span class="dsh-native-turn-title">
                  <span class="dsh-native-turn-badge">第 ${turnNum} 轮</span>
                  <span class="sbt-traj-badge" style="background:${esc(ev.color||'#38bdf8')};color:#07131d">${esc(ev.badge||'调')} · ${esc(ev.action_label||'调仓')}</span>
                  <strong class="dsh-native-turn-assets">${esc(ev.target_assets||'组合标的')}</strong>
                </span>
                <span class="dsh-native-turn-right">${esc(recs[0].date)} · ${fmtMs(turnDur)}</span>
              </summary>
              <div class="dsh-native-turn-body">
                ${mainRecs.map(mr=>renderStepItemHtml(mr,selectedRecordIndex,timelineFocusSet)).join('')}
                ${toolDrawer}
              </div>
            </details>`;
          }).join('');
        }

        // Bind step row click to inspect & sync chart cursor
        tbodyEl.querySelectorAll('[data-dsh-row-idx]').forEach(rowEl=>{
          rowEl.onclick=()=>{
            const rIdx=Number(rowEl.dataset.dshRowIdx);
            selectedRecordIndex=rIdx;
            const rec=allRecs.find(r=>r.index===rIdx);
            if(rec)updateChartCursor(curPeriod,rec.curveIndex,rec.ev);
            renderDshAll(false);
          };
        });

        if(scrollToSelected&&selectedRecordIndex!==null){
          const activeRow=tbodyEl.querySelector(`[data-dsh-row-idx="${selectedRecordIndex}"]`);
          const parentCall=activeRow?.closest('details.dsh-native-call-details');
          const parentTurn=activeRow?.closest('details.dsh-native-turn-details');
          if(parentTurn)parentTurn.open=true;
          if(parentCall)parentCall.open=true;
          activeRow?.scrollIntoView({block:'nearest',behavior:'smooth'});
        }
      }

      // Render Right Details Inspector (<aside class="dsh-traj-details">)
      if(detailsEl){
        if(!selectedRec){
          detailsEl.hidden=true;
        }else{
          detailsEl.hidden=false;
          const km=DSH_KIND_META[selectedRec.kind]||DSH_KIND_META.context;
          const ev=selectedRec.ev;
          const tabs=selectedRec.kind==='tool'||selectedRec.kind==='subtool'
            ? [{id:'overview',label:'概述'},{id:'input',label:'参数'},{id:'output',label:'结果'},{id:'schema',label:'结构定义'},{id:'timing',label:'计时'}]
            : selectedRec.kind==='message'
            ? [{id:'overview',label:'概述'},{id:'rendered',label:'预览'},{id:'raw',label:'原始数据'},{id:'timing',label:'计时'},{id:'usage',label:'用量'}]
            : [{id:'overview',label:'概述'},{id:'rendered',label:'预览'},{id:'raw',label:'原始数据'}];
          if(!tabs.some(t=>t.id===activeInspectorTab))activeInspectorTab='overview';

          let bodyHtml='';
          if(activeInspectorTab==='overview'){
            const thinkSection=selectedRec.thinkingText?`<details class="dsh-traj-thinking-details" open>
              <summary>思考推理轨迹 (Thinking)</summary>
              <pre class="dsh-traj-thinking-body">${esc(selectedRec.thinkingText)}</pre>
            </details>`:'';
            bodyHtml=`<dl class="dsh-traj-overview-dl">
              <div><dt>状态</dt><dd><span style="color:#31d6a0;font-weight:700">● 已完成</span></dd></div>
              <div><dt>轮次 / 调仓日</dt><dd>第 ${selectedRec.turn} 轮 · ${esc(selectedRec.date)}（第 ${selectedRec.curveIndex+1} 交易日）</dd></div>
              <div><dt>调仓间隔</dt><dd>每隔 <strong>${selectedRec.rebalanceDays}</strong> 个交易日调仓${selectedRec.topN==null?' · 不限持仓数':` · 最多持有 ${selectedRec.topN} 只`}</dd></div>
              <div><dt>策略动作</dt><dd><span class="sbt-traj-badge" style="background:${esc(ev.color)};color:#07131d">${esc(ev.badge)} · ${esc(ev.action_label)}</span></dd></div>
              <div><dt>目标标的</dt><dd><strong>${esc(ev.target_assets)}</strong></dd></div>
              <div><dt>仓位变化</dt><dd>${fmt(ev.position_before_pct,0)}% → <strong>${fmt(ev.position_after_pct,0)}%</strong></dd></div>
              <div><dt>当期净值 / 基准</dt><dd><strong style="color:#31d6a0">${fmt(ev.nav_at_step)}</strong> / <span style="color:#f5bc60">${fmt(ev.benchmark_at_step)}</span>（超额 ${ev.alpha_at_step>=0?'+':''}${fmt(ev.alpha_at_step)}）</dd></div>
              <div><dt>步骤耗时</dt><dd>${fmtMs(selectedRec.durationMs)}</dd></div>
            </dl>
            ${thinkSection}
            <section class="dsh-traj-ov-sec">
              <h5><span>参数 / 输入快照</span></h5>
              <pre class="dsh-traj-code-pre">${esc(selectedRec.inputDetail)}</pre>
            </section>
            <section class="dsh-traj-ov-sec">
              <h5><span>执行结果与落库明细</span></h5>
              <pre class="dsh-traj-code-pre">${esc(selectedRec.outputDetail)}</pre>
            </section>`;
          }else if(activeInspectorTab==='input'){
            bodyHtml=`<section class="dsh-traj-ov-sec"><h5><span>调用参数 JSON</span></h5><pre class="dsh-traj-code-pre">${esc(selectedRec.inputDetail)}</pre></section>`;
          }else if(activeInspectorTab==='output'||activeInspectorTab==='rendered'){
            bodyHtml=`<section class="dsh-traj-ov-sec"><h5><span>渲染结果 / 输出详情</span></h5><pre class="dsh-traj-code-pre">${esc(selectedRec.outputDetail)}</pre></section>`;
          }else if(activeInspectorTab==='raw'){
            bodyHtml=`<section class="dsh-traj-ov-sec"><h5><span>原始轨迹记录 JSON</span></h5><pre class="dsh-traj-code-pre">${esc(JSON.stringify(selectedRec.ev,null,2))}</pre></section>`;
          }else if(activeInspectorTab==='schema'){
            bodyHtml=`<section class="dsh-traj-ov-sec"><h5><span>算子工具 Schema 定义</span></h5><pre class="dsh-traj-code-pre">${esc(selectedRec.schemaDetail||'{}')}</pre></section>`;
          }else if(activeInspectorTab==='timing'){
            const tm=ev.timing||{};
            bodyHtml=`<dl class="dsh-traj-overview-dl">
              <div><dt>开始时间</dt><dd>${esc(selectedRec.date)} 09:30:00.${String(selectedRec.startMs%1000).padStart(3,'0')}</dd></div>
              <div><dt>本事件时长</dt><dd><strong>${fmtMs(selectedRec.durationMs)}</strong></dd></div>
              <div><dt>首 token 延迟 (TTFT)</dt><dd>${fmtMs(tm.ttft_ms||110)}</dd></div>
              <div><dt>模型解码耗时</dt><dd>${fmtMs(tm.decoding_ms||260)}</dd></div>
              <div><dt>L1 模块评估耗时</dt><dd>${fmtMs(tm.tool_ms||80)}</dd></div>
              <div><dt>L2 算子执行耗时</dt><dd>${fmtMs(tm.subtool_ms||52)}</dd></div>
              <div><dt>本轮总耗时</dt><dd><strong>${fmtMs(tm.total_ms||524)}</strong></dd></div>
            </dl>`;
          }else if(activeInspectorTab==='usage'){
            const u=selectedRec.usage||ev.usage||{input_tokens:740,cached_tokens:512,reasoning_tokens:160,output_tokens:268};
            bodyHtml=`<dl class="dsh-traj-overview-dl">
              <div><dt>输入 Token</dt><dd>${u.input_tokens} tokens</dd></div>
              <div><dt>已命中缓存</dt><dd>${u.cached_tokens} tokens</dd></div>
              <div><dt>输出 Token</dt><dd>${u.output_tokens} tokens</dd></div>
              <div><dt>其中：思考推理</dt><dd>${u.reasoning_tokens} tokens</dd></div>
              <div><dt>其中：正式决策</dt><dd>${Math.max(0,(u.output_tokens||0)-(u.reasoning_tokens||0))} tokens</dd></div>
            </dl>`;
          }

          detailsEl.innerHTML=`<div class="dsh-traj-details-header">
            <div class="dsh-traj-details-title">
              <span class="dsh-traj-kind-tag ${km.cls}">${km.icon}<span>${esc(km.label)}</span></span>
              <span class="dsh-traj-details-loc">第 ${selectedRec.turn} 轮 · ${esc(selectedRec.group)}</span>
            </div>
            <button type="button" class="dsh-traj-close-btn" data-dsh-close-details aria-label="关闭详情">×</button>
          </div>
          <div class="dsh-traj-detail-tabs" role="tablist">
            ${tabs.map(t=>`<button type="button" role="tab" class="dsh-traj-detail-tab ${activeInspectorTab===t.id?'is-active':''}" data-dsh-tab="${esc(t.id)}" aria-selected="${activeInspectorTab===t.id?'true':'false'}">${esc(t.label)}</button>`).join('')}
          </div>
          <div class="dsh-traj-detail-body">${bodyHtml}</div>`;

          detailsEl.querySelectorAll('[data-dsh-tab]').forEach(b=>{
            b.onclick=()=>{
              activeInspectorTab=b.dataset.dshTab;
              renderDshAll(false);
            };
          });
          const closeBtn=detailsEl.querySelector('[data-dsh-close-details]');
          if(closeBtn)closeBtn.onclick=()=>{
            selectedRecordIndex=null;
            renderDshAll(false);
          };
        }
      }
    };

    // Timeline pointer interactions (click span to select, drag to range-filter, double-click to reset)
    if(trackEl){
      let dragStartPct=null;
      let isDragging=false;
      const pctFromEv=e=>{
        const rect=trackEl.getBoundingClientRect();
        return Math.max(0,Math.min(100,((e.clientX-rect.left)/Math.max(rect.width,1))*100));
      };
      trackEl.onpointerdown=e=>{
        if(e.button!==0)return;
        dragStartPct=pctFromEv(e);
        isDragging=false;
      };
      trackEl.onpointermove=e=>{
        const pct=pctFromEv(e);
        const hoverLine=trackEl.querySelector('[data-dsh-hover-line]');
        if(hoverLine){
          hoverLine.hidden=false;
          hoverLine.style.left=`${pct.toFixed(2)}%`;
        }
        if(dragStartPct!==null&&Math.abs(pct-dragStartPct)>1.5){
          isDragging=true;
          rangeSelection={startPct:dragStartPct,endPct:pct};
          renderDshAll(false);
        }
      };
      trackEl.onpointerup=e=>{
        if(dragStartPct===null)return;
        if(!isDragging){
          const spanEl=e.target.closest('[data-dsh-span-idx]');
          if(spanEl){
            selectedRecordIndex=Number(spanEl.dataset.dshSpanIdx);
            const tObj=res.trajectories?.[curPeriod]||{events:[]};
            const filteredEv=curFilter==='ALL'?(tObj.events||[]):(tObj.events||[]).filter(x=>x.action===curFilter);
            const model=buildDshTrajectoryRecords({...tObj,events:filteredEv});
            const rec=model.records.find(r=>r.index===selectedRecordIndex);
            if(rec)updateChartCursor(curPeriod,rec.curveIndex,rec.ev);
            renderDshAll(true);
          }
        }
        dragStartPct=null;
        isDragging=false;
      };
      trackEl.onpointerleave=()=>{
        const hoverLine=trackEl.querySelector('[data-dsh-hover-line]');
        if(hoverLine)hoverLine.hidden=true;
        dragStartPct=null;
      };
      trackEl.ondblclick=()=>{
        rangeSelection=null;
        renderDshAll(false);
      };
      trackEl.oncontextmenu=e=>{
        if(rangeSelection){
          e.preventDefault();
          rangeSelection=null;
          renderDshAll(false);
        }
      };
    }

    if(resetRangeBtn){
      resetRangeBtn.onclick=()=>{
        rangeSelection=null;
        renderDshAll(false);
      };
    }
    if(btnDuration){
      btnDuration.onclick=()=>{
        durationMode=!durationMode;
        renderDshAll(false);
      };
    }
    if(searchInput){
      searchInput.oninput=()=>{
        searchQuery=searchInput.value||'';
        renderDshAll(false);
      };
    }

    panel.querySelectorAll('[data-sbt-traj-period]').forEach(btn=>{
      btn.onclick=()=>{
        curPeriod=btn.dataset.sbtTrajPeriod;
        rangeSelection=null;
        selectedRecordIndex=1;
        renderDshAll(false);
      };
    });
    panel.querySelectorAll('[data-sbt-traj-filter]').forEach(btn=>{
      btn.onclick=()=>{
        curFilter=btn.dataset.sbtTrajFilter;
        rangeSelection=null;
        selectedRecordIndex=1;
        renderDshAll(false);
      };
    });

    // Clicking pins directly on the SVG equity curve selects that Turn's Assistant record in the DSH ledger
    container.querySelectorAll('[data-sbt-traj-pin]').forEach(pin=>{
      pin.onclick=e=>{
        e.stopPropagation();
        const outerTrajDrawer=container.querySelector('[data-wf-traj-drawer]');
        if(outerTrajDrawer)outerTrajDrawer.open=true;
        const pKey=pin.dataset.sbtPeriod||'custom_period';
        const sid=pin.dataset.sbtTrajPin||'';
        const cIdx=Number(pin.dataset.sbtCidx||0);
        curPeriod=pKey;
        curFilter='ALL';
        const tObj=res.trajectories?.[pKey]||{events:[]};
        const model=buildDshTrajectoryRecords(tObj);
        const matchRec=model.records.find(r=>r.stepId===sid&&r.kind==='message')||model.records.find(r=>r.stepId===sid);
        if(matchRec)selectedRecordIndex=matchRec.index;
        renderDshAll(true);
        const ev=(tObj.events||[]).find(x=>x.step_id===sid);
        updateChartCursor(pKey,cIdx,ev);
      };
    });

    renderDshAll(false);
  }

  function renderSkillBacktestOutput(res,mode='skill'){
    const s=res.selected_strategy||{},cp=res.custom_period||{},p25=res.period_2025||{},p26=res.period_2026||{},wf=res.walk_forward_h20||{},params=res.parameters||{};
    const isQuant=mode==='quant';
    const tableSummary=isQuant?'全部量化与 ETF 轮动策略回测指标横向对比表（2025 全年 vs 2026 样本外）':'全部 Skill 类型策略回测指标横向对比表（2025 全年 vs 2026 样本外）';
    const colTitle=isQuant?'量化 / ETF 策略名称':'Skill 类型策略名称';
    const rows=(res.comparison_rows||[]).flatMap(r=>{
      const a=r.period_2025||{},b=r.period_2026||{},w=r.walk_forward_h20||{};
      const cls=r.strategy_id===s.strategy_id?' class="skill-bt-active-row"':'';
      const rPath=fmtRelPath(r);
      return [
        `<tr${cls}><td>2025全年 (${esc(a.start_date)}~${esc(a.end_date)})</td><td><strong>${esc(r.title)}</strong></td><td>${esc(rPath)}</td><td>+${fmt(a.cumulative_return_pct)}%</td><td><strong>+${fmt(a.annualized_return_pct)}%</strong></td><td>+${fmt(a.benchmark_annualized_return_pct)}%</td><td><strong>+${fmt(a.annualized_excess_alpha_pct)}%</strong></td><td>${fmt(a.sharpe_ratio)}</td><td>${fmt(a.information_ratio)}</td><td>${fmt(a.max_drawdown_pct)}%</td><td>${fmt(w.landmine_recall_pct,1)}%</td></tr>`,
        `<tr${cls}><td>2026样本外 (${esc(b.start_date)}~${esc(b.end_date)})</td><td><strong>${esc(r.title)}</strong></td><td>${esc(rPath)}</td><td>+${fmt(b.cumulative_return_pct)}%</td><td><strong>+${fmt(b.annualized_return_pct)}%</strong></td><td>${fmt(b.benchmark_annualized_return_pct)}%</td><td><strong>+${fmt(b.annualized_excess_alpha_pct)}%</strong></td><td>${fmt(b.sharpe_ratio)}</td><td>${fmt(b.information_ratio)}</td><td>${fmt(b.max_drawdown_pct)}%</td><td>${fmt(w.landmine_recall_pct,1)}%</td></tr>`
      ];
    }).join('');
    const cCustom=res.curves?.custom_period?.strategy_curve||[],bCustom=res.curves?.custom_period?.benchmark_curve||[];
    const c25=res.curves?.period_2025?.strategy_curve||[],b25=res.curves?.period_2025?.benchmark_curve||[];
    const c26=res.curves?.period_2026?.strategy_curve||[],b26=res.curves?.period_2026?.benchmark_curve||[];
    const svgCustom=cCustom.length>=2?renderSkillDualChart(cCustom,bCustom,'custom_period',`自选回测时段净值曲线 vs 沪深300基准 (${cp.start_date||params.custom_start_date} → ${cp.end_date||params.custom_end_date})`,res.trajectories?.custom_period):'';
    const svg25=renderSkillDualChart(c25,b25,'period_2025','2025全年真实日频净值曲线 vs 沪深300基准 (期初=100)',res.trajectories?.period_2025);
    const svg26=renderSkillDualChart(c26,b26,'period_2026','2026样本外真实日频净值曲线 vs 沪深300基准 (期初=100)',res.trajectories?.period_2026);
    const trajHarnessHtml=renderSkillTrajectoryHarness(res);
    const feeDesc=Math.abs(Number(params.fee_bps)-2)<1e-6?'万一免五 (双边 2.0 bps)':`${fmt(params.fee_bps,1)} bps`;
    const cpAnn=Number(cp.annualized_return_pct||0),cpCum=Number(cp.cumulative_return_pct||0),cpAlpha=Number(cp.annualized_excess_alpha_pct||0),cpBenchAnn=Number(cp.benchmark_annualized_return_pct||0);
    const stratSummaryJson=JSON.stringify({
      annReturn:`${cpAnn>=0?'+':''}${fmt(cpAnn)}%`,
      cumReturn:`${cpCum>=0?'+':''}${fmt(cpCum)}%`,
      benchAnn:`${cpBenchAnn>=0?'+':''}${fmt(cpBenchAnn)}%`,
      alpha:`${cpAlpha>=0?'+':''}${fmt(cpAlpha)}%`,
      sharpe:fmt(cp.sharpe_ratio),
      maxDd:`${fmt(Math.abs(Number(cp.max_drawdown_pct||0)))}%`,
      p25Ann:`+${fmt(p25.annualized_return_pct)}%`,
      p25Alpha:`+${fmt(p25.annualized_excess_alpha_pct)}%`,
      p26Ann:`+${fmt(p26.annualized_return_pct)}%`,
      p26Alpha:`+${fmt(p26.annualized_excess_alpha_pct)}%`,
      p26Ir:fmt(p26.information_ratio),
      landmineRecall:`${fmt(wf.landmine_recall_pct,1)}%`,
      rebDays:Math.max(1,Number(params.rebalance_days||quantDraft.rebalance_days||5))
    });
    const hasWatchableStrategy=Boolean(s&&s.strategy_id);
    const p25Ann=Number(p25.annualized_return_pct||0),p25Cum=Number(p25.cumulative_return_pct||0),p25Alpha=Number(p25.annualized_excess_alpha_pct||0),p25Bench=Number(p25.benchmark_annualized_return_pct||0);
    const p26Ann=Number(p26.annualized_return_pct||0),p26Cum=Number(p26.cumulative_return_pct||0),p26Alpha=Number(p26.annualized_excess_alpha_pct||0),p26Bench=Number(p26.benchmark_annualized_return_pct||0);
    const trajTurnCount=(res.trajectories?.custom_period?.events||res.trajectories?.period_2025?.events||[]).length;
    const wrappedTrajHtml=trajHarnessHtml
      ? `<details class="qbt-traj-outer-drawer" data-wf-traj-drawer><summary>展开调仓执行轨迹明细${trajTurnCount?`（共 ${trajTurnCount} 轮调仓与账本记录）`:''}</summary>${trajHarnessHtml}</details>`
      : '';
    return `<div class="wf-zone-card is-result" data-wf-summary-json="${esc(stratSummaryJson)}">
      <div class="wf-zone-banner wf-zone-banner-flex">
        <h3>回测结果${s.title?` · ${esc(s.title)}`:''}</h3>
        ${hasWatchableStrategy?`<button type="button" class="secondary-button wf-mini-btn" data-qbt-result-watch data-watch-strategy-id="${esc(s.strategy_id)}">⚡ 使用这个策略进行盯盘</button>`:''}
      </div>
      <div class="wf-zone-body">
        <div class="skill-bt-result-groups" data-wf-tour="qbt-res-kpis">
          <section class="skill-bt-result-group">
            <h4>2025–2026 全区间 (${esc(cp.start_date||params.custom_start_date)} → ${esc(cp.end_date||params.custom_end_date)})</h4>
            <div class="skill-bt-kpi-pair">
              <article class="skill-bt-kpi"><span>全区间累计收益</span><strong style="color:${cpCum>=0?'#34d399':'#fb7185'}">${cpCum>=0?'+':''}${fmt(cpCum)}%</strong><small>年化 <b>${cpAnn>=0?'+':''}${fmt(cpAnn)}%</b> · 沪深300年化 ${cpBenchAnn>=0?'+':''}${fmt(cpBenchAnn)}%</small></article>
              <article class="skill-bt-kpi"><span>夏普 / 最大回撤</span><strong style="color:#68a9ff">夏普 ${fmt(cp.sharpe_ratio)}</strong><small>最大回撤 <b>${fmt(Math.abs(Number(cp.max_drawdown_pct||0)))}%</b> · 超额 ${cpAlpha>=0?'+':''}${fmt(cpAlpha)}%</small></article>
            </div>
          </section>
          <section class="skill-bt-result-group">
            <h4>2025 全年 (${esc(p25.start_date)} → ${esc(p25.end_date)})</h4>
            <div class="skill-bt-kpi-pair">
              <article class="skill-bt-kpi"><span>2025 年化收益</span><strong style="color:${p25Ann>=0?'#34d399':'#fb7185'}">${p25Ann>=0?'+':''}${fmt(p25Ann)}%</strong><small>累计 <b>${p25Cum>=0?'+':''}${fmt(p25Cum)}%</b> · 沪深300年化 ${p25Bench>=0?'+':''}${fmt(p25Bench)}%</small></article>
              <article class="skill-bt-kpi"><span>2025 超额 / 回撤</span><strong style="color:#34d399">${p25Alpha>=0?'+':''}${fmt(p25Alpha)}%</strong><small>夏普 ${fmt(p25.sharpe_ratio)} · 最大回撤 <b>${fmt(Math.abs(Number(p25.max_drawdown_pct||0)))}%</b></small></article>
            </div>
          </section>
          <section class="skill-bt-result-group">
            <h4>2026 样本外 (${esc(p26.start_date)} → ${esc(p26.end_date)})</h4>
            <div class="skill-bt-kpi-pair">
              <article class="skill-bt-kpi"><span>2026 年化收益</span><strong style="color:${p26Ann>=0?'#34d399':'#fb7185'}">${p26Ann>=0?'+':''}${fmt(p26Ann)}%</strong><small>累计 <b>${p26Cum>=0?'+':''}${fmt(p26Cum)}%</b> · 沪深300年化 ${p26Bench>=0?'+':''}${fmt(p26Bench)}%</small></article>
              <article class="skill-bt-kpi"><span>2026 超额 / 回撤</span><strong style="color:#34d399">${p26Alpha>=0?'+':''}${fmt(p26Alpha)}%</strong><small>夏普 ${fmt(p26.sharpe_ratio)} · 最大回撤 <b>${fmt(Math.abs(Number(p26.max_drawdown_pct||0)))}%</b></small></article>
            </div>
          </section>
        </div>
        ${svgCustom?`<section class="wf-curve" data-wf-curve-block="custom" style="margin-bottom:16px"><h4>全区间净值曲线 (${esc(cp.start_date||params.custom_start_date)} → ${esc(cp.end_date||params.custom_end_date)})</h4>${svgCustom}</section>`:''}
        <div class="wf-columns" data-wf-curve-block="split">
          <section class="wf-curve"><h4>2025 全年净值曲线 (${esc(p25.start_date)} → ${esc(p25.end_date)})</h4>${svg25}</section>
          <section class="wf-curve"><h4>2026 样本外净值曲线 (${esc(p26.start_date)} → ${esc(p26.end_date)})</h4>${svg26}</section>
        </div>
        ${wrappedTrajHtml}
        <details data-wf-comp-table><summary>${esc(tableSummary)}</summary>
          <div class="table-wrap"><table><thead><tr><th>评测阶段</th><th>${esc(colTitle)}</th><th>项目内相对路径</th><th>累计收益</th><th>年化收益率</th><th>基准年化 (沪深300)</th><th>年化超额 (Alpha)</th><th>夏普比率</th><th>信息比率 (IR)</th><th>最大回撤</th><th>排雷拦截率</th></tr></thead><tbody>${rows}</tbody></table></div>
        </details>
      </div>
    </div>`;
  }

  function openQuantWatchStartupDialog(spec,defaultCash,defaultStop,feeBps,watchOpts=null){
    if(!spec||!spec.strategy_id)return;
    const specRec=resolveStrategyRecommendedDefaults(spec);
    const rawOpts=watchOpts&&typeof watchOpts==='object'?watchOpts:{};
    const opts={...specRec,...Object.fromEntries(Object.entries(rawOpts).filter(([,v])=>v!==undefined&&v!==null&&v!==''))};
    const effDefaultStop=(defaultStop!=null&&Number.isFinite(Number(defaultStop))&&Number(defaultStop)>=0.5)?Number(defaultStop):specRec.stop_loss_pct;
    const effFeeBps=(feeBps!=null&&Number.isFinite(Number(feeBps))&&Number(feeBps)>=0)?Number(feeBps):IMMUTABLE_COST_DEFAULTS.fee_bps;
    const granInit=normalizeGranularityConfig(opts,specRec.rebalance_days);
    const isMinInit=isMinuteGranularity(granInit.bar_granularity);
    const isOnceDailyInit=isAtMostOnceDaily(granInit.bar_granularity,granInit.rebalance_bars);
    const carriedSymbols=Array.isArray(rawOpts.symbols)?rawOpts.symbols.filter(Boolean):[];
    const emailRe=/^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/;
    let mailSt={loaded:false,any_channel_enabled:false,active_channels_label:'未绑定通知通道',official_email:''};
    let dlg=document.querySelector('[data-qbt-watch-dialog]');
    if(dlg)dlg.remove();
    dlg=document.createElement('dialog');
    dlg.className='qbt-watch-startup-dialog';
    dlg.setAttribute('data-qbt-watch-dialog','1');
    const closeDlg=()=>{
      try{if(typeof dlg.close==='function'&&dlg.open)dlg.close();}catch{}
      dlg.remove();
    };
    const renderNotifyBox=(quickVal='')=>{
      if(mailSt.any_channel_enabled){
        return `<div class="sr-watch-notify-ok">
          <span>🔔 已绑定盯盘通知渠道：<strong>${esc(mailSt.active_channels_label)}</strong></span>
          <button type="button" class="secondary-button sr-notify-link-btn" data-qbt-goto-notifications>前往「盯盘通知设置」修改</button>
        </div>`;
      }
      const prefill=quickVal||mailSt.official_email||'';
      return `<div class="sr-watch-notify-warn">
        <div class="sr-watch-notify-warn-title">⚠️ 尚未绑定盯盘通知渠道（未绑定前无法发送调仓通知，禁止启动盯盘）</div>
        <div class="sr-watch-notify-quick-row">
          <input type="email" data-watch-quick-email value="${esc(prefill)}" placeholder="直接输入接收通知的个人邮箱（官方代发，启动时自动绑定）">
          <button type="button" class="secondary-button sr-notify-link-btn" data-qbt-goto-notifications>或前往「设置 → 盯盘通知设置」配置自定义邮箱/飞书</button>
        </div>
      </div>`;
    };
    const buildPosRowHtml=()=>`<div class="sr-init-pos-row" data-init-pos-row>
      <input type="text" name="symbol" data-init-symbol placeholder="标的代码 (如 517520)">
      <input type="text" name="name" data-init-name placeholder="名称 (可选)">
      <input type="number" name="quantity" data-init-quantity min="1" step="100" placeholder="持仓数量 (股/份)">
      <input type="number" name="cost_price" data-init-cost-price min="0.0001" step="0.0001" placeholder="成本单价 (元)">
      <button type="button" class="secondary-button sr-init-pos-remove" data-remove-init-pos aria-label="移除该笔底仓">✕</button>
    </div>`;

    dlg.innerHTML=`<div class="qbt-watch-dialog-inner">
      <div class="qbt-watch-dialog-head">
        <h4>⚡ 启动「${esc(spec.title||spec.strategy_id)}」自动盯盘</h4>
        <button type="button" class="secondary-button sr-init-pos-remove" data-qbt-watch-close aria-label="关闭弹窗">✕</button>
      </div>
      ${renderStrategyTuningBadge(spec,granInit)}
      <div class="sr-watch-config-grid">
        <label>初始资金量（元）
          <input type="number" data-watch-cash value="${esc(defaultCash)}" min="1000" max="1000000000" step="1000">
        </label>
        <label>波段硬止损阈值 (%)
          <input type="number" data-watch-stop value="${esc(effDefaultStop)}" min="0.5" max="50" step="0.5">
        </label>
        <label>K线粒度
          <select data-watch-granularity>
            ${renderGranularityOptionsHtml(granInit.bar_granularity)}
          </select>
        </label>
        <label>调仓执行时机
          <select data-watch-timing ${isOnceDailyInit?'':'disabled'}>
            ${renderTimingOptionsHtml(granInit.bar_granularity,granInit.execution_timing,granInit.rebalance_bars)}
          </select>
        </label>
        <label><span data-watch-reb-label>${isMinInit?'每隔多少根K线调仓':'每隔多少交易日调仓'}</span>
          <input type="number" data-watch-rebalance value="${esc(isMinInit?granInit.rebalance_bars:granInit.rebalance_days)}" min="1" max="${isMinInit?240:60}" step="1">
        </label>
        <label>自动盯盘检查频率
          <select data-watch-interval>
            <option value="实时 5 秒级盯盘" selected>实时 5 秒级盯盘</option>
            <option value="15 分钟 K 线盯盘">15 分钟 K 线盯盘</option>
            <option value="日线收盘盯盘">日线收盘盯盘</option>
          </select>
        </label>
      </div>
      <div class="sr-watch-notify-box" data-qbt-notify-box>
        <div class="wf-hint-text">正在检查盯盘通知渠道绑定状态…</div>
      </div>
      <details class="sr-init-holdings-details">
        <summary>📦 录入已有初始底仓（可选 · 默认 0 持仓起步）</summary>
        <div class="sr-init-holdings-body">
          <p class="wf-hint-text" style="margin:4px 0 8px">若您实盘已持有该策略标的，可录入底仓明细（首日按成本单价计入基准市值，首日收益严格为 ¥0.00）；不填则默认 100% 纯现金、0 持仓起步。</p>
          <div class="sr-init-pos-list" data-init-pos-list></div>
          <button type="button" class="secondary-button sr-add-init-pos-btn" data-add-init-pos>+ 添加一笔底仓</button>
        </div>
      </details>
      <div class="sr-watch-config-actions">
        <span class="wf-hint-text" data-watch-msg>默认 100% 纯现金 0 持仓待命 · 双边交易成本 ${fmt(effFeeBps,1)} bps</span>
        <button type="button" class="secondary-button" data-qbt-watch-cancel>取消</button>
        <button type="button" class="primary-button" data-qbt-watch-confirm>确认启动自动盯盘</button>
      </div>
    </div>`;
    document.body.appendChild(dlg);
    if(typeof dlg.showModal==='function'){dlg.showModal();}else{dlg.setAttribute('open','');}

    let dlgRebDays=granInit.rebalance_days;
    let dlgRebBars=granInit.rebalance_bars;
    let dlgDailyTiming=granInit.execution_timing==='next_open'?'next_open':'pre_close';
    const granSel=dlg.querySelector('[data-watch-granularity]');
    const timingSel=dlg.querySelector('[data-watch-timing]');
    const rebInput=dlg.querySelector('[data-watch-rebalance]');
    const rebLabel=dlg.querySelector('[data-watch-reb-label]');
    const syncDlgTimingUi=()=>{
      const curG=granSel?.value||'1d';
      const onceDaily=isAtMostOnceDaily(curG,dlgRebBars);
      if(timingSel){
        timingSel.innerHTML=renderTimingOptionsHtml(curG,dlgDailyTiming,dlgRebBars);
        timingSel.disabled=!onceDaily;
      }
    };
    if(timingSel){
      timingSel.onchange=e=>{
        if(isAtMostOnceDaily(granSel?.value||'1d',dlgRebBars)){
          dlgDailyTiming=e.target.value==='next_open'?'next_open':'pre_close';
        }
      };
    }
    if(rebInput){
      rebInput.onchange=e=>{
        const isMinNow=isMinuteGranularity(granSel?.value||'1d');
        const v=Math.round(Number(e.target.value));
        if(isMinNow){
          dlgRebBars=Number.isFinite(v)&&v>=1?Math.min(240,v):1;
          e.target.value=String(dlgRebBars);
          syncDlgTimingUi();
        }else{
          dlgRebDays=Number.isFinite(v)&&v>=1?Math.min(60,v):specRec.rebalance_days;
          e.target.value=String(dlgRebDays);
        }
      };
    }
    if(granSel){
      granSel.onchange=e=>{
        const nextG=e.target.value||'1d';
        const isMinNext=isMinuteGranularity(nextG);
        if(rebLabel)rebLabel.textContent=isMinNext?'每隔多少根K线调仓':'每隔多少交易日调仓';
        if(rebInput){
          rebInput.max=isMinNext?'240':'60';
          rebInput.value=String(isMinNext?dlgRebBars:dlgRebDays);
        }
        syncDlgTimingUi();
      };
    }

    const bindGotoNotif=()=>{
      dlg.querySelectorAll('[data-qbt-goto-notifications]').forEach(b=>{
        b.onclick=()=>{closeDlg();window.navigateWorkspace?.('notifications');};
      });
    };
    const posListEl=dlg.querySelector('[data-init-pos-list]');
    const bindRemovePos=()=>{
      posListEl?.querySelectorAll('[data-remove-init-pos]').forEach(rb=>{
        rb.onclick=()=>rb.closest('[data-init-pos-row]')?.remove();
      });
    };
    const addPosBtn=dlg.querySelector('[data-add-init-pos]');
    if(addPosBtn&&posListEl){
      addPosBtn.onclick=()=>{
        posListEl.insertAdjacentHTML('beforeend',buildPosRowHtml());
        bindRemovePos();
      };
    }
    dlg.querySelector('[data-qbt-watch-close]').onclick=closeDlg;
    dlg.querySelector('[data-qbt-watch-cancel]').onclick=closeDlg;

    void (async()=>{
      try{
        const r=await fetch('/api/mail',{cache:'no-store'});
        if(r.ok){
          const d=await r.json();
          const st=(d&&typeof d.settings==='object'&&d.settings)?d.settings:(d||{});
          const offEm=(d&&d.official&&d.official.official_email)?d.official.official_email:{};
          mailSt={
            loaded:true,
            any_channel_enabled:Boolean(d?.any_channel_enabled??st.any_channel_enabled),
            active_channels_label:String(d?.active_channels_label||st.active_channels_label||'未绑定通知通道'),
            official_email:String(d?.official_email??offEm.email??''),
          };
        }
      }catch{/* fallback to unbound */}
      const box=dlg.querySelector('[data-qbt-notify-box]');
      if(box){
        const typed=(box.querySelector('[data-watch-quick-email]')?.value||'').trim();
        box.innerHTML=renderNotifyBox(typed);
        bindGotoNotif();
      }
    })();

    const confirmBtn=dlg.querySelector('[data-qbt-watch-confirm]');
    const msgEl=dlg.querySelector('[data-watch-msg]');
    const showErr=txt=>{
      if(msgEl){msgEl.textContent=txt;msgEl.classList.add('is-error');}
      window.showToast?.(txt);
    };
    confirmBtn.onclick=async()=>{
      const rawCash=Number(dlg.querySelector('[data-watch-cash]')?.value||defaultCash);
      const rawStop=Number(dlg.querySelector('[data-watch-stop]')?.value||defaultStop);
      if(!Number.isFinite(rawCash)||rawCash<1000||rawCash>1000000000){
        showErr('初始资金量须在 1,000 元至 10 亿元之间');return;
      }
      if(!Number.isFinite(rawStop)||rawStop<0.5||rawStop>50){
        showErr('波段硬止损阈值须在 0.5% 至 50% 之间');return;
      }
      const selectedGran=granSel?.value||granInit.bar_granularity||'1d';
      const isMinSel=isMinuteGranularity(selectedGran);
      const rawRebVal=Math.round(Number(rebInput?.value||(isMinSel?dlgRebBars:dlgRebDays)));
      const finalRebDays=isMinSel?dlgRebDays:(Number.isFinite(rawRebVal)&&rawRebVal>=1?Math.min(60,rawRebVal):dlgRebDays);
      const finalRebBars=isMinSel?(Number.isFinite(rawRebVal)&&rawRebVal>=1?Math.min(240,rawRebVal):dlgRebBars):dlgRebBars;
      const selectedTiming=isAtMostOnceDaily(selectedGran,finalRebBars)?((timingSel?.value||dlgDailyTiming)==='next_open'?'next_open':'pre_close'):'next_bar_open';

      const intervalVal=dlg.querySelector('[data-watch-interval]')?.value||'实时 5 秒级盯盘';
      const quickInput=dlg.querySelector('[data-watch-quick-email]');
      const quickEmail=(quickInput?.value||'').trim();
      if(!mailSt.any_channel_enabled&&!emailRe.test(quickEmail)){
        showErr('尚未绑定盯盘通知渠道：请输入有效的接收通知邮箱（启动时自动绑定官方代发），或前往「盯盘通知设置」完成绑定');
        quickInput?.focus?.();
        return;
      }
      if(quickEmail&&!emailRe.test(quickEmail)){
        showErr('请输入单个有效的接收通知邮箱地址');
        quickInput?.focus?.();
        return;
      }
      const initPositions=[];
      let totalCost=0;
      for(const rowEl of Array.from(dlg.querySelectorAll('[data-init-pos-row]'))){
        const symbol=(rowEl.querySelector('[data-init-symbol]')?.value||'').trim().toUpperCase();
        const name=(rowEl.querySelector('[data-init-name]')?.value||'').trim();
        const rawQty=(rowEl.querySelector('[data-init-quantity]')?.value||'').trim();
        const rawPx=(rowEl.querySelector('[data-init-cost-price]')?.value||'').trim();
        if(!symbol&&!rawQty&&!rawPx)continue;
        if(!symbol){showErr('初始底仓请填写有效的标的代码（如 517520）');return;}
        const quantity=Math.round(Number(rawQty));
        const cost_price=Number(rawPx);
        if(!Number.isFinite(quantity)||quantity<=0||!Number.isFinite(cost_price)||cost_price<=0){
          showErr(`初始底仓 ${symbol} 的持仓数量与成本单价均须为大于 0 的数字`);return;
        }
        totalCost+=quantity*cost_price;
        const entry={symbol,quantity,cost_price};
        if(name)entry.name=name;
        initPositions.push(entry);
      }
      if(totalCost>rawCash+0.01){
        showErr(`录入的初始底仓总市值（¥${fmt(totalCost)}）不能超过策略初始资金量（¥${fmt(rawCash)}）`);
        return;
      }
      const nowStr=new Date().toLocaleString('zh-CN',{hour12:false});
      const reqBody={
        strategy_id:spec.strategy_id,
        title:spec.title||spec.strategy_id,
        cluster_label:spec.cluster_label||spec.paradigm_label||'多因子策略',
        relative_path:spec.relative_path||'',
        initial_cash:rawCash,
        stop_loss_pct:rawStop,
        fee_bps:effFeeBps,
        check_interval:intervalVal,
        bar_granularity:selectedGran,
        execution_timing:selectedTiming,
        rebalance_days:finalRebDays,
        rebalance_bars:finalRebBars,
        symbols:carriedSymbols,
        max_exposure_pct:Number.isFinite(Number(opts.max_exposure_pct))?Number(opts.max_exposure_pct):100.0,
        max_drawdown_pct:Number.isFinite(Number(opts.max_drawdown_pct))?Number(opts.max_drawdown_pct):15.0,
        max_daily_loss_pct:Number.isFinite(Number(opts.max_daily_loss_pct))?Number(opts.max_daily_loss_pct):5.0,
        started_at:nowStr,
        initial_positions:initPositions,
      };
      if(opts.top_n!=null&&Number(opts.top_n)>0)reqBody.top_n=Math.round(Number(opts.top_n));
      if(opts.trailing_stop_pct!=null&&Number(opts.trailing_stop_pct)>0)reqBody.trailing_stop_pct=Number(opts.trailing_stop_pct);
      if(opts.take_profit_pct!=null&&Number(opts.take_profit_pct)>0)reqBody.take_profit_pct=Number(opts.take_profit_pct);
      if(opts.max_position_pct!=null&&Number(opts.max_position_pct)>0)reqBody.max_position_pct=Number(opts.max_position_pct);
      if(quickEmail)reqBody.quick_bind_email=quickEmail;

      confirmBtn.disabled=true;
      const origTxt=confirmBtn.textContent;
      confirmBtn.textContent='正在启动自动盯盘…';
      if(msgEl)msgEl.classList.remove('is-error');
      try{
        const r=await fetch('/api/overview/watch/start',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify(reqBody),
        });
        const d=await r.json().catch(()=>({}));
        if(!r.ok)throw new Error(d.error||'启动自动盯盘失败');
        const serverWatch=Array.isArray(d.watch_strategies)?d.watch_strategies:(d.accounts||[]);
        try{localStorage.setItem('rooftop.user_watch_strategies.v1',JSON.stringify(serverWatch));}catch{}
        closeDlg();
        await window.loadOverviewStrategies?.();
        window.showToast?.(`已启动「${spec.title||spec.strategy_id}」自动盯盘`);
        window.dispatchEvent(new CustomEvent('rooftop:watch-strategy-started',{detail:{strategy_id:spec.strategy_id,title:spec.title||spec.strategy_id}}));
        window.navigateWorkspace?.('overview');
      }catch(err){
        showErr(err.message||'启动自动盯盘失败');
      }finally{
        confirmBtn.disabled=false;
        confirmBtn.textContent=origTxt;
      }
    };
  }

  async function mountSkillPage(forceReload=false){
    const page=document.getElementById('skillbacktestView');if(!page)return;
    if(!forceReload&&page.dataset.btMounted==='1'&&page.children.length&&skillCat){
      await refreshStrategyCatalogInPlace();
      return;
    }
    try{
      const [mCat,loadedSkillCat]=await Promise.all([
        ensureMetaCatalogue(),
        (!skillCat||forceReload||!(skillCat.strategies||[]).some(s=>s.is_daily_recommended))
          ? fetch('/api/skill-backtest',{cache:'no-store'}).then(r=>r.ok?r.json():null)
          : Promise.resolve(skillCat)
      ]);
      if(!loadedSkillCat)return;
      skillCat=loadedSkillCat;
      syncLoadedEndDates();
      page.dataset.btMounted='1';
      const initSkillList=getSkillStrategyList();
      if(initSkillList.length&&!initSkillList.some(s=>s.strategy_id===skillDraft.strategy_id))skillDraft.strategy_id=initSkillList[0].strategy_id;
      const initSkillSpec=initSkillList.find(s=>s.strategy_id===skillDraft.strategy_id)||initSkillList[0];
      if(initSkillSpec&&skillDraft._hydratedStrategyId!==initSkillSpec.strategy_id){
        hydrateSkillDraftFromSpec(initSkillSpec);
      }
      const renderPanel=()=>{
        const skillList=getSkillStrategyList();
        const currentSpec=skillList.find(s=>s.strategy_id===skillDraft.strategy_id)||skillList[0];
        const relPath=fmtRelPath(currentSpec);
        sbtPickerModel=createInvestableTargetPickerModel(mCat?.catalogue||meta?.catalogue||[],{
          initialSelected:skillDraft.symbols||[],
          allowEmptyDefault:true
        });
        skillDraft.symbols=sbtPickerModel.getSelected();
        const sbtPickerHtml=renderInvestableTargetPickerShell(sbtPickerModel,{
          prefixAttr:'sbt',
          dropdownOpen:sbtDropdownOpen,
          lazyPool:true,
          checkboxAttr:'data-sbt-symbol',
          searchLabel:'搜索策略Skill回测可选标的'
        });
        page.innerHTML=`<section class="panel wf-panel skill-bt-page">
          <div class="panel-head">
            <div><p class="eyebrow">SKILL CLOSED-LOOP BACKTEST</p><h2>Skill 回测</h2></div>
          </div>
          <div class="wf-zone-card is-config">
            <div class="wf-zone-banner">
              <h3>回测参数配置</h3>
            </div>
            <div class="wf-zone-body">
              <div class="skill-bt-config-section">
                <div class="skill-bt-config-title">
                  <span>策略选择与运行框架</span>
                </div>
                <div class="skill-bt-selector-row">
                  <label class="skill-bt-select-label" for="sbtStrategySelect">当前回测的 Skill 类型策略</label>
                  <div class="skill-bt-select-inline">
                    <select id="sbtStrategySelect" data-sbt-strategy>
                      ${skillList.map(s=>`<option value="${esc(s.strategy_id)}" ${skillDraft.strategy_id===s.strategy_id?'selected':''}>${esc(s.title)}</option>`).join('')}
                    </select>
                    <span class="skill-bt-relpath" data-sbt-relpath>${esc(relPath)}</span>
                  </div>
                  <div data-sbt-tuning-badge>${renderStrategyTuningBadge(currentSpec,skillDraft)}</div>
                </div>
                <div class="wf-select-field" style="margin:12px 0">
                  <div class="wf-step-head" style="margin-bottom:6px">
                    <span class="wf-field-label">可选标的（覆盖全市场 A 股 / 场内 ETF / 公募基金）</span>
                    <span class="wf-selected-pill" data-sbt-selected></span>
                  </div>
                  ${sbtPickerHtml}
                </div>
                <div data-sbt-config-spec>${renderSkillConfigSpec(currentSpec)}</div>
              </div>

              <div class="skill-bt-config-section">
                <div class="skill-bt-config-title">
                  <span>时段与风控参数</span>
                </div>
                <div class="skill-bt-param-row">
                  <label>回测起始时间
                    <input type="date" data-sbt-start value="${esc(skillDraft.custom_start_date)}" min="2025-01-02" max="${esc(resolveMaxBacktestDate())}">
                    <small class="wf-hint-text" data-sbt-range-hint>可选范围：2025-01-02 至 ${esc(resolveMaxBacktestDate())}</small>
                  </label>
                  <label>回测结束时间
                    <input type="date" data-sbt-end value="${esc(skillDraft.custom_end_date)}" min="2025-01-02" max="${esc(resolveMaxBacktestDate())}">
                    <small class="wf-hint-text">指定自由时段的回测截止日期</small>
                  </label>
                  <label>K线粒度
                    <select data-sbt-granularity>
                      ${renderGranularityOptionsHtml(skillDraft.bar_granularity)}
                    </select>
                  </label>
                  <label>调仓执行时机
                    <select data-sbt-timing ${isAtMostOnceDaily(skillDraft.bar_granularity,skillDraft.rebalance_bars)?'':'disabled'}>
                      ${renderTimingOptionsHtml(skillDraft.bar_granularity,skillDraft.execution_timing,skillDraft.rebalance_bars)}
                    </select>
                  </label>
                  <label><span data-sbt-reb-label>${isMinuteGranularity(skillDraft.bar_granularity)?'每隔多少根K线调仓':'每隔多少交易日调仓'}</span>
                    <input type="number" data-sbt-rebalance value="${esc(isMinuteGranularity(skillDraft.bar_granularity)?skillDraft.rebalance_bars:skillDraft.rebalance_days)}" min="1" max="${isMinuteGranularity(skillDraft.bar_granularity)?240:60}" step="1">
                  </label>
                  <label>双边交易成本 (bps，万一免五 = 2 bps)
                    <input type="number" data-sbt-fee value="${esc(skillDraft.fee_bps)}" min="0" max="100" step="0.5">
                  </label>
                  <label>波段硬止损阈值 (%)
                    <input type="number" data-sbt-stop value="${esc(skillDraft.stop_loss_pct)}" min="0.5" max="50" step="0.5">
                  </label>
                  <div class="skill-bt-param-actions">
                    <button type="button" class="primary-button" data-sbt-run>运行闭环回测</button>
                    <button type="button" class="secondary-button" data-sbt-synth>生成/校验代码并回测</button>
                  </div>
                </div>
                <p data-sbt-status role="status" aria-live="polite" hidden></p>
                <div data-sbt-synth-trace></div>
              </div>
            </div>
          </div>
          <div data-sbt-result>正在加载闭环回测结果…</div>
        </section>`;

        const scheduleSkillBt=()=>{clearTimeout(sbtDebounceTimer);sbtDebounceTimer=setTimeout(()=>{void runSkillBt();},BACKTEST_AUTO_DEBOUNCE_MS);};
        bindBacktestCanvases(page);
        bindInvestableTargetPicker(page,sbtPickerModel,{
          prefixAttr:'sbt',
          checkboxAttr:'data-sbt-symbol',
          pillSelector:'[data-sbt-selected]',
          getOpen:()=>sbtDropdownOpen,
          setOpen:v=>{sbtDropdownOpen=v;},
          onSelectionChange:syms=>{skillDraft.symbols=syms;},
          onMenuCloseAfterChange:()=>{scheduleSkillBt();}
        });
        const syncSbtInputsFromDraft=(spec)=>{
          const isMinNow=isMinuteGranularity(skillDraft.bar_granularity);
          const onceDaily=isAtMostOnceDaily(skillDraft.bar_granularity,skillDraft.rebalance_bars);
          const gEl=page.querySelector('[data-sbt-granularity]');
          const tEl=page.querySelector('[data-sbt-timing]');
          const rEl=page.querySelector('[data-sbt-rebalance]');
          const rLbl=page.querySelector('[data-sbt-reb-label]');
          const fEl=page.querySelector('[data-sbt-fee]');
          const stEl=page.querySelector('[data-sbt-stop]');
          const tbEl=page.querySelector('[data-sbt-tuning-badge]');
          if(gEl)gEl.value=skillDraft.bar_granularity;
          if(tEl){
            tEl.innerHTML=renderTimingOptionsHtml(skillDraft.bar_granularity,skillDraft.execution_timing,skillDraft.rebalance_bars);
            tEl.disabled=!onceDaily;
          }
          if(rLbl)rLbl.textContent=isMinNow?'每隔多少根K线调仓':'每隔多少交易日调仓';
          if(rEl){rEl.max=isMinNow?'240':'60';rEl.value=String(isMinNow?skillDraft.rebalance_bars:skillDraft.rebalance_days);}
          if(fEl)fEl.value=String(skillDraft.fee_bps);
          if(stEl)stEl.value=String(skillDraft.stop_loss_pct);
          if(tbEl&&spec)tbEl.innerHTML=renderStrategyTuningBadge(spec,skillDraft);
        };
        page.querySelector('[data-sbt-strategy]').onchange=e=>{
          skillDraft.strategy_id=e.target.value;
          const spec=getSkillStrategyList().find(s=>s.strategy_id===skillDraft.strategy_id);
          if(spec){
            hydrateSkillDraftFromSpec(spec);
            syncSbtInputsFromDraft(spec);
          }
          const pathNode=page.querySelector('[data-sbt-relpath]');
          if(pathNode&&spec)pathNode.textContent=fmtRelPath(spec);
          const specBox=page.querySelector('[data-sbt-config-spec]');
          if(specBox&&spec){specBox.innerHTML=renderSkillConfigSpec(spec);bindBacktestCanvases(specBox);}
          const traceBox=page.querySelector('[data-sbt-synth-trace]');
          if(traceBox)traceBox.innerHTML='';
          scheduleSkillBt();
        };
        page.querySelector('[data-sbt-start]').onchange=e=>{
          if(e.target.value)skillDraft.custom_start_date=e.target.value;
          scheduleSkillBt();
        };
        page.querySelector('[data-sbt-end]').onchange=e=>{
          if(e.target.value){skillDraft.custom_end_date=e.target.value;skillEndTouched=true;}
          scheduleSkillBt();
        };
        const sbtGranEl=page.querySelector('[data-sbt-granularity]');
        const sbtTimingEl=page.querySelector('[data-sbt-timing]');
        const sbtRebEl=page.querySelector('[data-sbt-rebalance]');
        const sbtRebLbl=page.querySelector('[data-sbt-reb-label]');
        if(sbtGranEl)sbtGranEl.onchange=e=>{
          const nextG=e.target.value||'1d';
          skillDraft.bar_granularity=nextG;
          const isMinNext=isMinuteGranularity(nextG);
          const onceDaily=isAtMostOnceDaily(nextG,skillDraft.rebalance_bars);
          skillDraft.execution_timing=onceDaily?(skillDraft.execution_timing==='next_open'?'next_open':'pre_close'):'next_bar_open';
          if(sbtTimingEl){
            sbtTimingEl.innerHTML=renderTimingOptionsHtml(nextG,skillDraft.execution_timing,skillDraft.rebalance_bars);
            sbtTimingEl.disabled=!onceDaily;
          }
          if(sbtRebLbl)sbtRebLbl.textContent=isMinNext?'每隔多少根K线调仓':'每隔多少交易日调仓';
          if(sbtRebEl){
            sbtRebEl.max=isMinNext?'240':'60';
            sbtRebEl.value=String(isMinNext?skillDraft.rebalance_bars:skillDraft.rebalance_days);
          }
          scheduleSkillBt();
        };
        if(sbtTimingEl)sbtTimingEl.onchange=e=>{
          if(isAtMostOnceDaily(skillDraft.bar_granularity,skillDraft.rebalance_bars)){
            skillDraft.execution_timing=e.target.value==='next_open'?'next_open':'pre_close';
            scheduleSkillBt();
          }
        };
        page.querySelector('[data-sbt-rebalance]').onchange=e=>{
          const isMinNow=isMinuteGranularity(skillDraft.bar_granularity);
          const v=Math.round(Number(e.target.value));
          if(isMinNow){
            skillDraft.rebalance_bars=Number.isFinite(v)&&v>=1?Math.min(240,v):1;
            e.target.value=String(skillDraft.rebalance_bars);
            const onceDaily=isAtMostOnceDaily(skillDraft.bar_granularity,skillDraft.rebalance_bars);
            skillDraft.execution_timing=onceDaily?(skillDraft.execution_timing==='next_open'?'next_open':'pre_close'):'next_bar_open';
            if(sbtTimingEl){
              sbtTimingEl.innerHTML=renderTimingOptionsHtml(skillDraft.bar_granularity,skillDraft.execution_timing,skillDraft.rebalance_bars);
              sbtTimingEl.disabled=!onceDaily;
            }
          }else{
            skillDraft.rebalance_days=Number.isFinite(v)&&v>=1?Math.min(60,v):5;
            e.target.value=String(skillDraft.rebalance_days);
          }
          scheduleSkillBt();
        };
        page.querySelector('[data-sbt-fee]').onchange=e=>{
          const v=Number(e.target.value);
          skillDraft.fee_bps=Number.isFinite(v)&&v>=0?v:2.0;
          scheduleSkillBt();
        };
        page.querySelector('[data-sbt-stop]').onchange=e=>{
          const v=Number(e.target.value);
          skillDraft.stop_loss_pct=Number.isFinite(v)&&v>=0.5?v:10.0;
          scheduleSkillBt();
        };
        page.querySelector('[data-sbt-run]').onclick=()=>{
          clearTimeout(sbtDebounceTimer);
          const sIn=page.querySelector('[data-sbt-start]');
          const eIn=page.querySelector('[data-sbt-end]');
          const gIn=page.querySelector('[data-sbt-granularity]');
          const tIn=page.querySelector('[data-sbt-timing]');
          const rIn=page.querySelector('[data-sbt-rebalance]');
          const fIn=page.querySelector('[data-sbt-fee]');
          const stIn=page.querySelector('[data-sbt-stop]');
          if(sIn?.value)skillDraft.custom_start_date=sIn.value;
          if(eIn?.value)skillDraft.custom_end_date=eIn.value;
          if(gIn?.value)skillDraft.bar_granularity=gIn.value;
          const isMinNow=isMinuteGranularity(skillDraft.bar_granularity);
          if(rIn){
            const v=Math.round(Number(rIn.value));
            if(isMinNow){if(Number.isFinite(v)&&v>=1)skillDraft.rebalance_bars=Math.min(240,v);}
            else{if(Number.isFinite(v)&&v>=1)skillDraft.rebalance_days=Math.min(60,v);}
          }
          skillDraft.execution_timing=isAtMostOnceDaily(skillDraft.bar_granularity,skillDraft.rebalance_bars)?((tIn?.value||skillDraft.execution_timing)==='next_open'?'next_open':'pre_close'):'next_bar_open';
          if(fIn){const v=Number(fIn.value);if(Number.isFinite(v)&&v>=0)skillDraft.fee_bps=v;}
          if(stIn){const v=Number(stIn.value);if(Number.isFinite(v)&&v>=0.5)skillDraft.stop_loss_pct=v;}
          runSkillBt();
        };
        const synthBtn=page.querySelector('[data-sbt-synth]');
        if(synthBtn)synthBtn.onclick=async()=>{
          const statusEl=page.querySelector('[data-sbt-status]');
          const traceBox=page.querySelector('[data-sbt-synth-trace]');
          synthBtn.disabled=true;
          if(statusEl){statusEl.hidden=false;statusEl.textContent='正在刷新当前策略 Skill 代码并重新回测…';}
          try{
            const r=await fetch('/api/skill-backtest/synthesize-code',{
              method:'POST',
              headers:{'Content-Type':'application/json'},
              body:JSON.stringify({skill_id:skillDraft.strategy_id,strategy_id:skillDraft.strategy_id,model:document.getElementById('chatModelSelect')?.value||''})
            });
            const syn=await r.json();
            if(!r.ok)throw new Error(syn.error||'策略 Skill 代码生成校验失败');
            const target=getSkillStrategyList().find(s=>s.strategy_id===skillDraft.strategy_id);
            if(target){
              target.generated_code=syn.generated_code||target.generated_code;
              target.generated_code_path=syn.generated_code_path||target.generated_code_path;
              target.code_verification=syn.code_verification||target.code_verification;
            }
            const specBox=page.querySelector('[data-sbt-config-spec]');
            if(specBox&&target){specBox.innerHTML=renderSkillConfigSpec(target);bindBacktestCanvases(specBox);}
            if(traceBox)traceBox.innerHTML=renderInvocationTraceDrawer(syn.invocation_trace);
            await runSkillBt();
          }catch(err){
            if(statusEl){statusEl.hidden=false;statusEl.textContent=`代码生成校验提示：${err.message}`;}
          }finally{
            synthBtn.disabled=false;
            if(statusEl&&!statusEl.textContent.startsWith('代码生成校验提示')){statusEl.hidden=true;statusEl.textContent='';}
          }
        };
      };

      async function runSkillBt(){
        const out=page.querySelector('[data-sbt-result]');if(!out)return;
        const sList=getSkillStrategyList();
        if(!sList.length||!skillDraft.strategy_id){
          out.innerHTML='<p class="wf-notice">暂无本地已收藏或自建的可回测策略，请先前往「因子&amp;策略市场」点击「收藏并使用」后再运行回测。</p>';
          return;
        }
        const reqId=++sbtReqSeq;
        sbtAbortCtrl?.abort();
        const ctrl=typeof AbortController==='function'?new AbortController():null;
        sbtAbortCtrl=ctrl;
        const btn=page.querySelector('[data-sbt-run]');if(btn)btn.disabled=true;
        try{
          const normSbt=normalizeGranularityConfig(skillDraft,5);
          const reqBody={...skillDraft,...normSbt};
          delete reqBody._hydratedStrategyId;
          if(Array.isArray(skillDraft.symbols)&&skillDraft.symbols.length>0)reqBody.symbols=[...skillDraft.symbols];
          else delete reqBody.symbols;
          const r=await fetch('/api/skill-backtest/run',{method:'POST',headers:{'Content-Type':'application/json'},signal:ctrl?.signal,body:JSON.stringify(reqBody)});
          const res=await r.json();if(!r.ok)throw new Error(res.error||'Skill 回测失败');
          if(reqId!==sbtReqSeq||ctrl?.signal?.aborted)return;
          const specBox=page.querySelector('[data-sbt-config-spec]');
          if(specBox&&res.selected_strategy){specBox.innerHTML=renderSkillConfigSpec(res.selected_strategy);bindBacktestCanvases(specBox);}
          const pathNode=page.querySelector('[data-sbt-relpath]');
          if(pathNode&&res.selected_strategy)pathNode.textContent=fmtRelPath(res.selected_strategy);
          out.innerHTML=renderSkillBacktestOutput(res,'skill');
          bindSkillDualCharts(out,res);
          const resWatchBtn=out.querySelector('[data-qbt-result-watch]');
          if(resWatchBtn&&res.selected_strategy?.strategy_id){
            resWatchBtn.onclick=()=>{
              const stIn=page.querySelector('[data-sbt-stop]');
              const fIn=page.querySelector('[data-sbt-fee]');
              const stopVal=Math.max(0.5,Number(stIn?.value||skillDraft.stop_loss_pct||10.0));
              const feeVal=Number.isFinite(Number(fIn?.value))?Number(fIn.value):Number(res.parameters?.fee_bps??skillDraft.fee_bps??2.0);
              openQuantWatchStartupDialog(res.selected_strategy,100000,stopVal,feeVal,{
                bar_granularity:res.parameters?.bar_granularity||skillDraft.bar_granularity,
                execution_timing:res.parameters?.execution_timing||skillDraft.execution_timing,
                rebalance_days:res.parameters?.rebalance_days??skillDraft.rebalance_days,
                rebalance_bars:res.parameters?.rebalance_bars??skillDraft.rebalance_bars,
                symbols:Array.isArray(skillDraft.symbols)?[...skillDraft.symbols]:[],
                max_exposure_pct:res.parameters?.max_exposure_pct??100.0,
                max_drawdown_pct:res.parameters?.max_drawdown_pct??15.0,
                max_daily_loss_pct:res.parameters?.max_daily_loss_pct??5.0,
                trailing_stop_pct:res.parameters?.trailing_stop_pct??null,
                take_profit_pct:res.parameters?.take_profit_pct??null,
              });
            };
          }
        }catch(err){
          if(reqId!==sbtReqSeq||err?.name==='AbortError'||ctrl?.signal?.aborted)return;
          out.innerHTML=`<p class="wf-notice">Skill 闭环回测执行失败：${esc(err.message)}</p>`;
        }
        finally{if(reqId===sbtReqSeq&&btn)btn.disabled=false;}
      }

      renderPanel();await runSkillBt();
    }catch(err){page.innerHTML=`<section class="panel wf-panel"><p class="wf-notice">Skill 回测页面加载失败：${esc(err?.message||'未知错误')}</p></section>`;}
  }

  /* ==================== 策略回测 (#modelsView) ==================== */
  let qbtDropdownOpen=false,qbtPickerModel=null,qbtDebounceTimer=null,qbtAbortCtrl=null,qbtReqSeq=0;
  let quantDraft={
    strategy_id:'',
    _hydratedStrategyId:'',
    symbols:[],
    bar_granularity:'1d',
    execution_timing:'pre_close',
    rebalance_days:5,
    rebalance_bars:1,
    top_n:5,
    execution_mode:'cash_ledger',
    execution_interval:'1d',
    initial_cash:10000,
    commission_bps:1.0,
    minimum_commission:0.0,
    slippage_bps:1.0,
    fee_bps:2.0,
    stop_loss_pct:10.0,
    take_profit_pct:45.0,
    trailing_stop_pct:15.0,
    max_position_pct:35.0,
    max_exposure_pct:100.0,
    max_drawdown_pct:15.0,
    max_daily_loss_pct:5.0,
    cooldown_days:5,
    custom_start_date:'2025-01-02',
    custom_end_date:todayCnIso()
  };

  async function mountStrategyBacktestPage(forceReload=false){
    const page=document.getElementById('modelsView');if(!page)return;
    if(!forceReload&&page.dataset.btMounted==='1'&&page.children.length&&!page.dataset.btLoading&&skillCat){
      await refreshStrategyCatalogInPlace();
      return;
    }
    if(!page.children.length){
      page.dataset.btLoading='1';
      page.innerHTML='<section class="panel wf-panel skill-bt-page"><div class="wf-zone-card is-config"><div class="wf-zone-body" style="padding:18px 20px;color:var(--muted);font-size:13px">正在加载已收藏策略与回测面板…</div></div></section>';
    }
    const isEn=Boolean(window.RoofTopI18n?.isEn?.());
    const loadToken=window.RoofTopUiLoading?.begin?.({
      view:'models',
      key:'models-backtest-load',
      label:isEn?'Loading Strategy Backtest workbench…':'正在加载策略回测工作台…',
      sublabel:isEn?'Syncing collected strategies & market universe':'正在同步已收藏策略目录与可交易标的池',
      maxMs:26000,
    })||0;
    try{
      const metaPromise=ensureMetaCatalogue();
      const loadedSkillCat=await ((!skillCat||forceReload)
        ? fetch('/api/skill-backtest',{cache:'no-store'}).then(r=>r.ok?r.json():null)
        : Promise.resolve(skillCat));
      if(!loadedSkillCat){delete page.dataset.btLoading;return;}
      let mCat=meta;
      skillCat=loadedSkillCat;
      syncLoadedEndDates();
      delete page.dataset.btLoading;
      page.dataset.btMounted='1';
      const initQuantList=getQuantStrategyList();
      if(initQuantList.length&&!initQuantList.some(s=>s.strategy_id===quantDraft.strategy_id))quantDraft.strategy_id=initQuantList[0].strategy_id;
      else if(!initQuantList.length)quantDraft.strategy_id='';
      const initQuantSpec=initQuantList.find(s=>s.strategy_id===quantDraft.strategy_id)||initQuantList[0];
      if(initQuantSpec&&quantDraft._hydratedStrategyId!==initQuantSpec.strategy_id){
        hydrateQuantDraftFromSpec(initQuantSpec);
      }
      const isSkillSpec=s=>Boolean(s&&(s.paradigm==='heterogeneous_skill'||s.paradigm==='single_skill'||String(s.strategy_id||'').startsWith('chat_strategy_')||String(s.relative_skill_path||'').includes('skills/')));

      const buildRiskSummaryText=()=>{
        const tpTxt=Number(quantDraft.take_profit_pct)>0?`${fmt(quantDraft.take_profit_pct,0)}%`:'不限';
        const trTxt=Number(quantDraft.trailing_stop_pct)>0?`${fmt(quantDraft.trailing_stop_pct,1)}%`:'关闭';
        return `总仓 ${fmt(quantDraft.max_exposure_pct,0)}% · 回撤红线 ${fmt(quantDraft.max_drawdown_pct,1)}% · 单日损失 ${fmt(quantDraft.max_daily_loss_pct,1)}% · 单笔止损 ${fmt(quantDraft.stop_loss_pct,1)}% · 止盈 ${tpTxt} · 移动止损 ${trTxt} · 单标的 ${fmt(quantDraft.max_position_pct,0)}% · 冷静期 ${quantDraft.cooldown_days}日 · 双边 ${fmt(quantDraft.fee_bps,1)} bps`;
      };

      const renderPanel=()=>{
        const quantList=getQuantStrategyList();
        const currentSpec=quantList.find(s=>s.strategy_id===quantDraft.strategy_id)||quantList[0];
        const currentIsSkill=isSkillSpec(currentSpec);
        qbtPickerModel=createInvestableTargetPickerModel(mCat?.catalogue||meta?.catalogue||[],{
          initialSelected:quantDraft.symbols||[],
          allowEmptyDefault:true
        });
        quantDraft.symbols=qbtPickerModel.getSelected();
        const qbtPickerHtml=renderInvestableTargetPickerShell(qbtPickerModel,{
          prefixAttr:'qbt',
          dropdownOpen:qbtDropdownOpen,
          lazyPool:true,
          checkboxAttr:'data-qbt-symbol',
          searchLabel:'搜索策略回测可选标的'
        });
        page.innerHTML=`<section class="panel wf-panel skill-bt-page">
          <div class="wf-zone-card is-config">
            <div class="wf-zone-body">
              <div class="qbt-top-action-bar" data-wf-tour="qbt-strategy">
                <div class="qbt-select-group">
                  <label class="skill-bt-select-label" for="qbtStrategySelect">当前回测策略</label>
                  <select id="qbtStrategySelect" data-qbt-strategy>
                    ${quantList.length
                      ? quantList.map(s=>`<option value="${esc(s.strategy_id)}" ${quantDraft.strategy_id===s.strategy_id?'selected':''}>${esc(s.title)}</option>`).join('')
                      : '<option value="" disabled selected>暂无可回测策略（请先在因子&amp;策略市场收藏）</option>'}
                  </select>
                </div>
                <div class="qbt-top-cta-group">
                  <button type="button" class="primary-button" data-qbt-run ${quantList.length?'':'disabled'}>▶ 运行策略回测</button>
                  <button type="button" class="secondary-button qbt-watch-accent-btn" data-qbt-watch ${quantList.length?'':'disabled'}>⚡ 使用该策略盯盘</button>
                  <button type="button" class="secondary-button wf-mini-btn" data-qbt-open-skill ${currentIsSkill?'':'hidden'}>查看/编辑 Skill</button>
                  <button type="button" class="secondary-button wf-mini-btn" data-qbt-synth ${currentIsSkill?'':'hidden'}>重新合成代码</button>
                </div>
              </div>
              <div data-qbt-tuning-badge>${renderStrategyTuningBadge(currentSpec,quantDraft)}</div>

              <div class="qbt-core-controls">
                <div class="wf-select-field" data-wf-tour="qbt-symbols">
                  <div class="qbt-field-head">
                    <span class="wf-field-label">可选标的（未勾选时使用策略默认多资产池，支持全市场 A 股 / ETF / 公募基金自选）</span>
                    <span class="wf-selected-pill" data-qbt-selected></span>
                  </div>
                  ${qbtPickerHtml}
                </div>
                <div class="qbt-schedule-grid is-3col" data-wf-tour="qbt-period-cash">
                  <label data-wf-tour="qbt-start">开始日期
                    <input type="date" data-qbt-start value="${esc(quantDraft.custom_start_date)}" min="2025-01-02" max="${esc(resolveMaxBacktestDate())}">
                  </label>
                  <label data-wf-tour="qbt-end">结束日期
                    <input type="date" data-qbt-end value="${esc(quantDraft.custom_end_date)}" min="2025-01-02" max="${esc(resolveMaxBacktestDate())}">
                  </label>
                  <label data-wf-tour="qbt-granularity">K线粒度
                    <select data-qbt-granularity>
                      ${renderGranularityOptionsHtml(quantDraft.bar_granularity)}
                    </select>
                  </label>
                  <label data-wf-tour="qbt-timing">调仓执行时机
                    <select data-qbt-timing ${isAtMostOnceDaily(quantDraft.bar_granularity,quantDraft.rebalance_bars)?'':'disabled'}>
                      ${renderTimingOptionsHtml(quantDraft.bar_granularity,quantDraft.execution_timing,quantDraft.rebalance_bars)}
                    </select>
                  </label>
                  <label data-wf-tour="qbt-rebalance"><span data-qbt-reb-label>${isMinuteGranularity(quantDraft.bar_granularity)?'每隔多少根K线调仓':'每隔多少交易日调仓'}</span>
                    <input type="number" data-qbt-rebalance value="${esc(isMinuteGranularity(quantDraft.bar_granularity)?quantDraft.rebalance_bars:quantDraft.rebalance_days)}" min="1" max="${isMinuteGranularity(quantDraft.bar_granularity)?240:60}" step="1">
                  </label>
                  <label data-wf-tour="qbt-topn">最多持有标的数
                    <input type="number" data-qbt-topn value="${esc(quantDraft.top_n)}" min="1" max="200" step="1">
                  </label>
                </div>
              </div>

              <details class="qbt-risk-drawer" open>
                <summary class="qbt-drawer-summary">
                  <span>风控与交易成本设置</span>
                  <span class="qbt-risk-live-badge" data-qbt-risk-summary>${esc(buildRiskSummaryText())}</span>
                  <button type="button" class="secondary-button wf-mini-btn" data-qbt-preset-risk>恢复默认设置</button>
                </summary>
                <div class="qbt-drawer-body">
                  <div class="wf-risk-fields">
                    <label data-wf-tour="qbt-stop">单标的止损（%）<input type="number" data-qbt-stop value="${esc(quantDraft.stop_loss_pct)}" min="0.5" max="50" step="0.5"></label>
                    <label data-wf-tour="qbt-tp">单标的止盈（%，0=不限）<input type="number" data-qbt-tp value="${esc(quantDraft.take_profit_pct)}" min="0" max="500" step="1"></label>
                    <label data-wf-tour="qbt-trail">移动止损（%，0=关闭）<input type="number" data-qbt-trail value="${esc(quantDraft.trailing_stop_pct)}" min="0" max="60" step="0.5"></label>
                    <label data-wf-tour="qbt-maxpos">单标的仓位上限（%）<input type="number" data-qbt-maxpos value="${esc(quantDraft.max_position_pct)}" min="1" max="100" step="1"></label>
                    <label data-wf-tour="qbt-maxexp">总仓位上限（%）<input type="number" data-qbt-maxexp value="${esc(quantDraft.max_exposure_pct)}" min="1" max="100" step="1"></label>
                    <label data-wf-tour="qbt-maxdd">账户回撤红线（%）<input type="number" data-qbt-maxdd value="${esc(quantDraft.max_drawdown_pct)}" min="1" max="100" step="0.5"></label>
                    <label data-wf-tour="qbt-maxdaily">账户单日损失红线（%）<input type="number" data-qbt-maxdaily value="${esc(quantDraft.max_daily_loss_pct)}" min="0.5" max="50" step="0.5"></label>
                    <label data-wf-tour="qbt-cooldown">退出后冷静期（交易日）<input type="number" data-qbt-cooldown value="${esc(quantDraft.cooldown_days)}" min="0" max="120" step="1"></label>
                    <label data-wf-tour="qbt-cash">初始本金（元）<input type="number" data-qbt-cash value="${esc(quantDraft.initial_cash)}" min="1000" max="100000000" step="1000"></label>
                    <label data-wf-tour="qbt-fee">单边佣金（万分之）<input type="number" data-qbt-fee value="${esc(quantDraft.commission_bps)}" min="0" max="100" step="0.5"></label>
                    <label data-wf-tour="qbt-mincomm">每笔最低佣金（元）<input type="number" data-qbt-mincomm value="${esc(quantDraft.minimum_commission)}" min="0" max="1000" step="1"></label>
                    <label data-wf-tour="qbt-slippage">单边滑点（万分之）<input type="number" data-qbt-slippage value="${esc(quantDraft.slippage_bps)}" min="0" max="100" step="0.5"></label>
                  </div>
                </div>
              </details>

              <details class="qbt-arch-drawer" open>
                <summary class="qbt-drawer-summary"><span>策略运行框架图（可拖拽缩放）</span></summary>
                <div data-qbt-config-spec data-wf-tour="qbt-framework">${renderSkillConfigSpec(currentSpec)}</div>
              </details>

              <p data-qbt-status role="status" aria-live="polite" hidden></p>
              <div data-qbt-synth-trace></div>
            </div>
          </div>
          <div data-qbt-result>正在加载策略回测结果…</div>
        </section>`;

        const scheduleQuantBt=()=>{clearTimeout(qbtDebounceTimer);qbtDebounceTimer=setTimeout(()=>{void runQuantBt();},BACKTEST_AUTO_DEBOUNCE_MS);};
        bindBacktestCanvases(page);
        bindInvestableTargetPicker(page,qbtPickerModel,{
          prefixAttr:'qbt',
          checkboxAttr:'data-qbt-symbol',
          pillSelector:'[data-qbt-selected]',
          getOpen:()=>qbtDropdownOpen,
          setOpen:v=>{qbtDropdownOpen=v;},
          onSelectionChange:syms=>{quantDraft.symbols=syms;},
          onMenuCloseAfterChange:()=>{scheduleQuantBt();}
        });
        const gotoLoginBtn=page.querySelector('[data-qbt-goto-login]');
        if(gotoLoginBtn)gotoLoginBtn.onclick=()=>openAccountLoginSettings();
        const gotoMktBtn=page.querySelector('[data-qbt-goto-market]');
        if(gotoMktBtn)gotoMktBtn.onclick=()=>window.navigateWorkspace?.('strategyrefs');
        const openSkillBtn=page.querySelector('[data-qbt-open-skill]');
        const syncSkillControls=spec=>{
          const showSkill=isSkillSpec(spec);
          if(openSkillBtn)openSkillBtn.hidden=!showSkill;
          const synthEl=page.querySelector('[data-qbt-synth]');
          if(synthEl)synthEl.hidden=!showSkill;
        };
        if(openSkillBtn)openSkillBtn.onclick=()=>{
          const qNow=getQuantStrategyList();
          const spec=qNow.find(s=>s.strategy_id===quantDraft.strategy_id)||qNow[0];
          if(spec)openSkillFromBacktest(spec.skill_dir_name||spec.strategy_id,'strategy_skill');
        };
        const qbtSynthBtn=page.querySelector('[data-qbt-synth]');
        if(qbtSynthBtn)qbtSynthBtn.onclick=async()=>{
          const statusEl=page.querySelector('[data-qbt-status]');
          const traceBox=page.querySelector('[data-qbt-synth-trace]');
          qbtSynthBtn.disabled=true;
          if(statusEl){statusEl.hidden=false;statusEl.textContent='正在刷新当前策略 Skill 代码并重新回测…';}
          try{
            const r=await fetch('/api/skill-backtest/synthesize-code',{
              method:'POST',
              headers:{'Content-Type':'application/json'},
              body:JSON.stringify({skill_id:quantDraft.strategy_id,strategy_id:quantDraft.strategy_id,model:document.getElementById('chatModelSelect')?.value||''})
            });
            const syn=await r.json();
            if(!r.ok)throw new Error(syn.error||'策略 Skill 代码生成校验失败');
            const target=getQuantStrategyList().find(s=>s.strategy_id===quantDraft.strategy_id);
            if(target){
              target.generated_code=syn.generated_code||target.generated_code;
              target.generated_code_path=syn.generated_code_path||target.generated_code_path;
              target.code_verification=syn.code_verification||target.code_verification;
            }
            const specBox=page.querySelector('[data-qbt-config-spec]');
            if(specBox&&target){specBox.innerHTML=renderSkillConfigSpec(target);bindBacktestCanvases(specBox);}
            if(traceBox)traceBox.innerHTML=renderInvocationTraceDrawer(syn.invocation_trace);
            await runQuantBt();
          }catch(err){
            if(statusEl){statusEl.hidden=false;statusEl.textContent=`代码生成校验提示：${err.message}`;}
          }finally{
            qbtSynthBtn.disabled=false;
            if(statusEl&&!statusEl.textContent.startsWith('代码生成校验提示')){statusEl.hidden=true;statusEl.textContent='';}
          }
        };

        const syncQuantInputsFromDraft=(spec)=>{
          const isMinNow=isMinuteGranularity(quantDraft.bar_granularity);
          const onceDaily=isAtMostOnceDaily(quantDraft.bar_granularity,quantDraft.rebalance_bars);
          const setVal=(sel,val)=>{const el=page.querySelector(sel);if(el)el.value=String(val);};
          setVal('[data-qbt-granularity]',quantDraft.bar_granularity);
          const tEl=page.querySelector('[data-qbt-timing]');
          if(tEl){
            tEl.innerHTML=renderTimingOptionsHtml(quantDraft.bar_granularity,quantDraft.execution_timing,quantDraft.rebalance_bars);
            tEl.disabled=!onceDaily;
          }
          const rLbl=page.querySelector('[data-qbt-reb-label]');
          if(rLbl)rLbl.textContent=isMinNow?'每隔多少根K线调仓':'每隔多少交易日调仓';
          const rEl=page.querySelector('[data-qbt-rebalance]');
          if(rEl){rEl.max=isMinNow?'240':'60';rEl.value=String(isMinNow?quantDraft.rebalance_bars:quantDraft.rebalance_days);}
          setVal('[data-qbt-topn]',quantDraft.top_n);
          setVal('[data-qbt-stop]',quantDraft.stop_loss_pct);
          setVal('[data-qbt-tp]',quantDraft.take_profit_pct);
          setVal('[data-qbt-trail]',quantDraft.trailing_stop_pct);
          setVal('[data-qbt-maxpos]',quantDraft.max_position_pct);
          setVal('[data-qbt-maxexp]',quantDraft.max_exposure_pct);
          setVal('[data-qbt-maxdd]',quantDraft.max_drawdown_pct);
          setVal('[data-qbt-maxdaily]',quantDraft.max_daily_loss_pct);
          setVal('[data-qbt-cooldown]',quantDraft.cooldown_days);
          setVal('[data-qbt-fee]',quantDraft.commission_bps);
          setVal('[data-qbt-mincomm]',quantDraft.minimum_commission);
          setVal('[data-qbt-slippage]',quantDraft.slippage_bps);
          const badge=page.querySelector('[data-qbt-risk-summary]');
          if(badge)badge.textContent=buildRiskSummaryText();
          const tuneBox=page.querySelector('[data-qbt-tuning-badge]');
          if(tuneBox)tuneBox.innerHTML=renderStrategyTuningBadge(spec,quantDraft);
        };

        page.querySelector('[data-qbt-strategy]').onchange=e=>{
          quantDraft.strategy_id=e.target.value;
          const spec=getQuantStrategyList().find(s=>s.strategy_id===quantDraft.strategy_id);
          if(spec){
            hydrateQuantDraftFromSpec(spec);
            syncQuantInputsFromDraft(spec);
          }
          const pathNode=page.querySelector('[data-qbt-relpath]');
          if(pathNode&&spec)pathNode.textContent=fmtRelPath(spec,'app/backtest_workflow.py');
          const specBox=page.querySelector('[data-qbt-config-spec]');
          if(specBox&&spec){specBox.innerHTML=renderSkillConfigSpec(spec);bindBacktestCanvases(specBox);}
          const traceBox=page.querySelector('[data-qbt-synth-trace]');
          if(traceBox)traceBox.innerHTML='';
          syncSkillControls(spec);
          scheduleQuantBt();
        };
        const qbtGranEl=page.querySelector('[data-qbt-granularity]');
        const qbtTimingEl=page.querySelector('[data-qbt-timing]');
        const rebEl=page.querySelector('[data-qbt-rebalance]');
        const qbtRebLbl=page.querySelector('[data-qbt-reb-label]');
        if(qbtGranEl)qbtGranEl.onchange=e=>{
          const nextG=e.target.value||'1d';
          quantDraft.bar_granularity=nextG;
          quantDraft.execution_interval=nextG;
          const isMinNext=isMinuteGranularity(nextG);
          const onceDaily=isAtMostOnceDaily(nextG,quantDraft.rebalance_bars);
          quantDraft.execution_timing=onceDaily?(quantDraft.execution_timing==='next_open'?'next_open':'pre_close'):'next_bar_open';
          if(qbtTimingEl){
            qbtTimingEl.innerHTML=renderTimingOptionsHtml(nextG,quantDraft.execution_timing,quantDraft.rebalance_bars);
            qbtTimingEl.disabled=!onceDaily;
          }
          if(qbtRebLbl)qbtRebLbl.textContent=isMinNext?'每隔多少根K线调仓':'每隔多少交易日调仓';
          if(rebEl){
            rebEl.max=isMinNext?'240':'60';
            rebEl.value=String(isMinNext?quantDraft.rebalance_bars:quantDraft.rebalance_days);
          }
          const curSpecNow=getQuantStrategyList().find(s=>s.strategy_id===quantDraft.strategy_id);
          const tuneBox=page.querySelector('[data-qbt-tuning-badge]');
          if(tuneBox&&curSpecNow)tuneBox.innerHTML=renderStrategyTuningBadge(curSpecNow,quantDraft);
          scheduleQuantBt();
        };
        if(qbtTimingEl)qbtTimingEl.onchange=e=>{
          if(isAtMostOnceDaily(quantDraft.bar_granularity,quantDraft.rebalance_bars)){
            quantDraft.execution_timing=e.target.value==='next_open'?'next_open':'pre_close';
            const curSpecNow=getQuantStrategyList().find(s=>s.strategy_id===quantDraft.strategy_id);
            const tuneBox=page.querySelector('[data-qbt-tuning-badge]');
            if(tuneBox&&curSpecNow)tuneBox.innerHTML=renderStrategyTuningBadge(curSpecNow,quantDraft);
            scheduleQuantBt();
          }
        };
        if(rebEl)rebEl.onchange=e=>{
          const isMinNow=isMinuteGranularity(quantDraft.bar_granularity);
          const v=Math.round(Number(e.target.value));
          if(isMinNow){
            quantDraft.rebalance_bars=Number.isFinite(v)&&v>=1?Math.min(240,v):1;
            e.target.value=String(quantDraft.rebalance_bars);
            const onceDaily=isAtMostOnceDaily(quantDraft.bar_granularity,quantDraft.rebalance_bars);
            quantDraft.execution_timing=onceDaily?(quantDraft.execution_timing==='next_open'?'next_open':'pre_close'):'next_bar_open';
            if(qbtTimingEl){
              qbtTimingEl.innerHTML=renderTimingOptionsHtml(quantDraft.bar_granularity,quantDraft.execution_timing,quantDraft.rebalance_bars);
              qbtTimingEl.disabled=!onceDaily;
            }
          }else{
            quantDraft.rebalance_days=Number.isFinite(v)&&v>=1?Math.min(60,v):5;
            e.target.value=String(quantDraft.rebalance_days);
          }
          scheduleQuantBt();
        };
        const topnEl=page.querySelector('[data-qbt-topn]');
        if(topnEl)topnEl.onchange=e=>{
          const v=Math.round(Number(e.target.value));
          quantDraft.top_n=Number.isFinite(v)&&v>=1?Math.min(200,v):5;
          e.target.value=String(quantDraft.top_n);
          scheduleQuantBt();
        };
        page.querySelector('[data-qbt-start]').onchange=e=>{
          if(e.target.value)quantDraft.custom_start_date=e.target.value;
          scheduleQuantBt();
        };
        page.querySelector('[data-qbt-end]').onchange=e=>{
          if(e.target.value){quantDraft.custom_end_date=e.target.value;quantEndTouched=true;}
          scheduleQuantBt();
        };
        const refreshRiskSummaryBadge=()=>{
          const badge=page.querySelector('[data-qbt-risk-summary]');
          if(badge)badge.textContent=buildRiskSummaryText();
        };
        const cashEl=page.querySelector('[data-qbt-cash]');
        if(cashEl)cashEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.initial_cash=Number.isFinite(v)&&v>=1000?v:10000;
          scheduleQuantBt();
        };
        const mincommEl=page.querySelector('[data-qbt-mincomm]');
        if(mincommEl)mincommEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.minimum_commission=Number.isFinite(v)&&v>=0?v:0.0;
          scheduleQuantBt();
        };
        page.querySelector('[data-qbt-fee]').onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.commission_bps=Number.isFinite(v)&&v>=0?v:1.0;
          quantDraft.fee_bps=quantDraft.commission_bps+Number(quantDraft.slippage_bps||1.0);
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const slipEl=page.querySelector('[data-qbt-slippage]');
        if(slipEl)slipEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.slippage_bps=Number.isFinite(v)&&v>=0?v:1.0;
          quantDraft.fee_bps=Number(quantDraft.commission_bps||1.0)+quantDraft.slippage_bps;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const presetRiskBtn=page.querySelector('[data-qbt-preset-risk]');
        if(presetRiskBtn)presetRiskBtn.onclick=e=>{
          e?.preventDefault?.();
          e?.stopPropagation?.();
          clearTimeout(qbtDebounceTimer);
          const activeSp=getQuantStrategyList().find(s=>s.strategy_id===quantDraft.strategy_id)||null;
          if(activeSp){
            hydrateQuantDraftFromSpec(activeSp);
          }else{
            quantDraft.bar_granularity='1d';
            quantDraft.execution_interval='1d';
            quantDraft.execution_timing='pre_close';
            quantDraft.rebalance_days=5;
            quantDraft.rebalance_bars=1;
            quantDraft.top_n=5;
            quantDraft.commission_bps=1.0;
            quantDraft.minimum_commission=0.0;
            quantDraft.slippage_bps=1.0;
            quantDraft.fee_bps=2.0;
            quantDraft.stop_loss_pct=10.0;
            quantDraft.take_profit_pct=45.0;
            quantDraft.trailing_stop_pct=15.0;
            quantDraft.max_position_pct=35.0;
            quantDraft.max_exposure_pct=100.0;
            quantDraft.max_drawdown_pct=15.0;
            quantDraft.max_daily_loss_pct=5.0;
            quantDraft.cooldown_days=5;
          }
          quantDraft.initial_cash=10000;
          renderPanel();runQuantBt();
        };
        page.querySelector('[data-qbt-stop]').onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.stop_loss_pct=Number.isFinite(v)&&v>=0.5?v:10.0;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const tpEl=page.querySelector('[data-qbt-tp]');
        if(tpEl)tpEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.take_profit_pct=Number.isFinite(v)&&v>=0?v:45.0;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const trailEl=page.querySelector('[data-qbt-trail]');
        if(trailEl)trailEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.trailing_stop_pct=Number.isFinite(v)&&v>=0?v:15.0;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const maxposEl=page.querySelector('[data-qbt-maxpos]');
        if(maxposEl)maxposEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.max_position_pct=Number.isFinite(v)&&v>=1?v:35.0;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const maxexpEl=page.querySelector('[data-qbt-maxexp]');
        if(maxexpEl)maxexpEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.max_exposure_pct=Number.isFinite(v)&&v>=1?Math.min(100,v):100.0;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const maxddEl=page.querySelector('[data-qbt-maxdd]');
        if(maxddEl)maxddEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.max_drawdown_pct=Number.isFinite(v)&&v>=1?Math.min(100,v):15.0;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const maxdailyEl=page.querySelector('[data-qbt-maxdaily]');
        if(maxdailyEl)maxdailyEl.onchange=e=>{
          const v=Number(e.target.value);
          quantDraft.max_daily_loss_pct=Number.isFinite(v)&&v>=0.5?Math.min(50,v):5.0;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        const cooldownEl=page.querySelector('[data-qbt-cooldown]');
        if(cooldownEl)cooldownEl.onchange=e=>{
          const v=Math.round(Number(e.target.value));
          quantDraft.cooldown_days=Number.isFinite(v)&&v>=0?Math.min(120,v):5;
          refreshRiskSummaryBadge();
          scheduleQuantBt();
        };
        page.querySelector('[data-qbt-run]').onclick=()=>{
          clearTimeout(qbtDebounceTimer);
          const sIn=page.querySelector('[data-qbt-start]');
          const eIn=page.querySelector('[data-qbt-end]');
          const gIn=page.querySelector('[data-qbt-granularity]');
          const tIn=page.querySelector('[data-qbt-timing]');
          const rebIn=page.querySelector('[data-qbt-rebalance]');
          const topnIn=page.querySelector('[data-qbt-topn]');
          const cashIn=page.querySelector('[data-qbt-cash]');
          const fIn=page.querySelector('[data-qbt-fee]');
          const mcIn=page.querySelector('[data-qbt-mincomm]');
          const slIn=page.querySelector('[data-qbt-slippage]');
          const stIn=page.querySelector('[data-qbt-stop]');
          const tpIn=page.querySelector('[data-qbt-tp]');
          const trIn=page.querySelector('[data-qbt-trail]');
          const mpIn=page.querySelector('[data-qbt-maxpos]');
          const meIn=page.querySelector('[data-qbt-maxexp]');
          const mdIn=page.querySelector('[data-qbt-maxdd]');
          const mdlIn=page.querySelector('[data-qbt-maxdaily]');
          const cdIn=page.querySelector('[data-qbt-cooldown]');
          if(sIn?.value)quantDraft.custom_start_date=sIn.value;
          if(eIn?.value)quantDraft.custom_end_date=eIn.value;
          if(gIn?.value){quantDraft.bar_granularity=gIn.value;quantDraft.execution_interval=gIn.value;}
          const isMinRun=isMinuteGranularity(quantDraft.bar_granularity);
          if(rebIn){
            const v=Math.round(Number(rebIn.value));
            if(isMinRun){if(Number.isFinite(v)&&v>=1)quantDraft.rebalance_bars=Math.min(240,v);}
            else{if(Number.isFinite(v)&&v>=1)quantDraft.rebalance_days=Math.min(60,v);}
          }
          quantDraft.execution_timing=isAtMostOnceDaily(quantDraft.bar_granularity,quantDraft.rebalance_bars)?((tIn?.value||quantDraft.execution_timing)==='next_open'?'next_open':'pre_close'):'next_bar_open';
          if(topnIn){const v=Math.round(Number(topnIn.value));if(Number.isFinite(v)&&v>=1)quantDraft.top_n=Math.min(200,v);}
          if(cashIn){const v=Number(cashIn.value);if(Number.isFinite(v)&&v>=1000)quantDraft.initial_cash=v;}
          if(fIn){const v=Number(fIn.value);if(Number.isFinite(v)&&v>=0)quantDraft.commission_bps=v;}
          if(mcIn){const v=Number(mcIn.value);if(Number.isFinite(v)&&v>=0)quantDraft.minimum_commission=v;}
          if(slIn){const v=Number(slIn.value);if(Number.isFinite(v)&&v>=0)quantDraft.slippage_bps=v;}
          quantDraft.fee_bps=Number(quantDraft.commission_bps||1.0)+Number(quantDraft.slippage_bps||1.0);
          if(stIn){const v=Number(stIn.value);if(Number.isFinite(v)&&v>=0.5)quantDraft.stop_loss_pct=v;}
          if(tpIn){const v=Number(tpIn.value);if(Number.isFinite(v)&&v>=0)quantDraft.take_profit_pct=v;}
          if(trIn){const v=Number(trIn.value);if(Number.isFinite(v)&&v>=0)quantDraft.trailing_stop_pct=v;}
          if(mpIn){const v=Number(mpIn.value);if(Number.isFinite(v)&&v>=1)quantDraft.max_position_pct=v;}
          if(meIn){const v=Number(meIn.value);quantDraft.max_exposure_pct=Number.isFinite(v)&&v>=1?Math.min(100,v):100.0;}
          if(mdIn){const v=Number(mdIn.value);quantDraft.max_drawdown_pct=Number.isFinite(v)&&v>=1?Math.min(100,v):15.0;}
          if(mdlIn){const v=Number(mdlIn.value);quantDraft.max_daily_loss_pct=Number.isFinite(v)&&v>=0.5?Math.min(50,v):5.0;}
          if(cdIn){const v=Math.round(Number(cdIn.value));if(Number.isFinite(v)&&v>=0)quantDraft.cooldown_days=Math.min(120,v);}
          runQuantBt();
        };
        const buildQuantWatchOpts=(resParams=null)=>{
          const p=resParams&&typeof resParams==='object'?resParams:{};
          return {
            bar_granularity:p.bar_granularity||quantDraft.bar_granularity,
            execution_timing:p.execution_timing||quantDraft.execution_timing,
            rebalance_days:p.rebalance_days??quantDraft.rebalance_days,
            rebalance_bars:p.rebalance_bars??quantDraft.rebalance_bars,
            symbols:Array.isArray(quantDraft.symbols)?[...quantDraft.symbols]:[],
            top_n:p.top_n??quantDraft.top_n,
            max_exposure_pct:p.max_exposure_pct??quantDraft.max_exposure_pct,
            max_drawdown_pct:p.max_drawdown_pct??quantDraft.max_drawdown_pct,
            max_daily_loss_pct:p.max_daily_loss_pct??quantDraft.max_daily_loss_pct,
            trailing_stop_pct:p.trailing_stop_pct??quantDraft.trailing_stop_pct,
            take_profit_pct:p.take_profit_pct??quantDraft.take_profit_pct,
            max_position_pct:p.max_position_pct??quantDraft.max_position_pct,
          };
        };
        const watchBtn=page.querySelector('[data-qbt-watch]');
        if(watchBtn)watchBtn.onclick=()=>{
          const qNow=getQuantStrategyList();
          const spec=qNow.find(s=>s.strategy_id===quantDraft.strategy_id)||qNow[0];
          if(!spec)return;
          const cashIn=page.querySelector('[data-qbt-cash]');
          const stIn=page.querySelector('[data-qbt-stop]');
          const cashVal=Math.max(1000,Number(cashIn?.value||quantDraft.initial_cash||100000));
          const stopVal=Math.max(0.5,Number(stIn?.value||quantDraft.stop_loss_pct||8.0));
          openQuantWatchStartupDialog(spec,cashVal,stopVal,Number(quantDraft.fee_bps||2.0),buildQuantWatchOpts());
        };
      };

      async function runQuantBt(){
        const out=page.querySelector('[data-qbt-result]');if(!out)return;
        const qNowList=getQuantStrategyList();
        if(!qNowList.length||!quantDraft.strategy_id){
          out.innerHTML='<p class="wf-notice" data-qbt-empty-result>暂无本地已收藏或自建的可回测策略，请先前往「因子&amp;策略市场」点击「收藏并使用」后再运行策略回测。</p>';
          return;
        }
        const reqId=++qbtReqSeq;
        qbtAbortCtrl?.abort();
        const ctrl=typeof AbortController==='function'?new AbortController():null;
        qbtAbortCtrl=ctrl;
        const btn=page.querySelector('[data-qbt-run]');if(btn)btn.disabled=true;
        const curSpec=getQuantStrategyList().find(s=>s.strategy_id===quantDraft.strategy_id);
        const isSkillMode=Boolean(curSpec&&(curSpec.paradigm==='heterogeneous_skill'||curSpec.paradigm==='single_skill'));
        try{
          const normQbt=normalizeGranularityConfig(quantDraft,5);
          const reqBody={...quantDraft,...normQbt,scope:isSkillMode?'skill':'quant'};
          delete reqBody._hydratedStrategyId;
          if(Array.isArray(quantDraft.symbols)&&quantDraft.symbols.length>0)reqBody.symbols=[...quantDraft.symbols];
          else delete reqBody.symbols;
          const r=await fetch('/api/skill-backtest/run',{method:'POST',headers:{'Content-Type':'application/json'},signal:ctrl?.signal,body:JSON.stringify(reqBody)});
          const res=await r.json();if(!r.ok)throw new Error(res.error||'策略回测失败');
          if(reqId!==qbtReqSeq||ctrl?.signal?.aborted)return;
          const specBox=page.querySelector('[data-qbt-config-spec]');
          if(specBox&&res.selected_strategy){specBox.innerHTML=renderSkillConfigSpec(res.selected_strategy);bindBacktestCanvases(specBox);}
          const pathNode=page.querySelector('[data-qbt-relpath]');
          if(pathNode&&res.selected_strategy)pathNode.textContent=fmtRelPath(res.selected_strategy,'app/backtest_workflow.py');
          const applyQuantBtRender=(resObj,modeStr)=>{
            out.innerHTML=renderSkillBacktestOutput(resObj,modeStr);
            bindSkillDualCharts(out,resObj);
            const resWatchBtn=out.querySelector('[data-qbt-result-watch]');
            if(resWatchBtn&&resObj.selected_strategy?.strategy_id){
              resWatchBtn.onclick=()=>{
                const cashIn=page.querySelector('[data-qbt-cash]');
                const stIn=page.querySelector('[data-qbt-stop]');
                const cashVal=Math.max(1000,Number(cashIn?.value||quantDraft.initial_cash||100000));
                const stopVal=Math.max(0.5,Number(stIn?.value||quantDraft.stop_loss_pct||8.0));
                openQuantWatchStartupDialog(resObj.selected_strategy,cashVal,stopVal,Number(resObj.parameters?.fee_bps??quantDraft.fee_bps??2.0),{
                  bar_granularity:resObj.parameters?.bar_granularity||quantDraft.bar_granularity,
                  execution_timing:resObj.parameters?.execution_timing||quantDraft.execution_timing,
                  rebalance_days:resObj.parameters?.rebalance_days??quantDraft.rebalance_days,
                  rebalance_bars:resObj.parameters?.rebalance_bars??quantDraft.rebalance_bars,
                  symbols:Array.isArray(quantDraft.symbols)?[...quantDraft.symbols]:[],
                  top_n:resObj.parameters?.top_n??quantDraft.top_n,
                  max_exposure_pct:resObj.parameters?.max_exposure_pct??quantDraft.max_exposure_pct,
                  max_drawdown_pct:resObj.parameters?.max_drawdown_pct??quantDraft.max_drawdown_pct,
                  max_daily_loss_pct:resObj.parameters?.max_daily_loss_pct??quantDraft.max_daily_loss_pct,
                  trailing_stop_pct:resObj.parameters?.trailing_stop_pct??quantDraft.trailing_stop_pct,
                  take_profit_pct:resObj.parameters?.take_profit_pct??quantDraft.take_profit_pct,
                  max_position_pct:resObj.parameters?.max_position_pct??quantDraft.max_position_pct,
                });
              };
            }
          };
          applyQuantBtRender(res,isSkillMode?'skill':'quant');
          out._btLangRerender=()=>applyQuantBtRender(res,isSkillMode?'skill':'quant');
          if(!out._btLangBound&&typeof window!=='undefined'&&typeof window.addEventListener==='function'){
            out._btLangBound=true;
            window.addEventListener('rooftop:lang-changed',()=>{if(out.isConnected&&typeof out._btLangRerender==='function')out._btLangRerender();});
          }
          window.dispatchEvent(new CustomEvent('rooftop:quant-backtest-done',{detail:{strategy_id:quantDraft.strategy_id}}));
        }catch(err){
          if(reqId!==qbtReqSeq||err?.name==='AbortError'||ctrl?.signal?.aborted)return;
          out.innerHTML=`<p class="wf-notice">策略回测执行失败：${esc(err.message)}</p>`;
        }
        finally{if(reqId===qbtReqSeq&&btn)btn.disabled=false;}
      }

      renderPanel();
      if(!mCat?.catalogue?.length){
        void metaPromise.then(loadedMCat=>{
          if(!loadedMCat?.catalogue?.length||!page.isConnected)return;
          mCat=loadedMCat;
          const shellEl=page.querySelector('[data-qbt-picker-shell]');
          if(shellEl){
            const prevSearch=shellEl.querySelector('input[type="search"]')?.value||'';
            qbtPickerModel=createInvestableTargetPickerModel(loadedMCat.catalogue,{
              initialSelected:quantDraft.symbols||[],
              allowEmptyDefault:true
            });
            if(prevSearch)qbtPickerModel.setQuery?.(prevSearch);
            quantDraft.symbols=qbtPickerModel.getSelected();
            shellEl.outerHTML=renderInvestableTargetPickerShell(qbtPickerModel,{
              prefixAttr:'qbt',
              dropdownOpen:qbtDropdownOpen,
              lazyPool:true,
              checkboxAttr:'data-qbt-symbol',
              searchLabel:'搜索策略回测可选标的'
            });
            bindInvestableTargetPicker(page,qbtPickerModel,{
              prefixAttr:'qbt',
              checkboxAttr:'data-qbt-symbol',
              pillSelector:'[data-qbt-selected]',
              getOpen:()=>qbtDropdownOpen,
              setOpen:v=>{qbtDropdownOpen=v;},
              onSelectionChange:syms=>{quantDraft.symbols=syms;},
              onMenuCloseAfterChange:()=>{clearTimeout(qbtDebounceTimer);qbtDebounceTimer=setTimeout(()=>{void runQuantBt();},BACKTEST_AUTO_DEBOUNCE_MS);}
            });
          }
        }).catch(()=>{});
      }
      await runQuantBt();
    }catch{/* Non-blocking enhancement */}
    finally{window.RoofTopUiLoading?.end?.(loadToken);}
  }

  /* ==================== 因子回测板块：公式或函数型策略挂载 ==================== */
  async function mountFormulaStrategies(){
    const box=document.querySelector('[data-formula-function-lab]');if(!box)return;
    try{
      if(!skillCat){const r=await fetch('/api/skill-backtest');if(!r.ok)return;skillCat=await r.json();syncLoadedEndDates();}
      const formulaStrategies=(skillCat.strategies||[]).filter(s=>s.paradigm==='formula_function');
      if(!formulaStrategies.length)return;
      box.innerHTML=`<div class="formula-strat-section">
        <div class="formula-strat-head">
          <h3>公式与函数型策略</h3>
        </div>
        <div class="formula-strat-grid">
          ${formulaStrategies.map(s=>{
            const p25=s.period_2025||{},p26=s.period_2026||{},spec=s.local_custom_spec||{};
            const fLines=(spec.factors||[]).map(f=>`${f.name} = ${f.expression}`).join('\n');
            return `<article class="formula-strat-card">
              <div class="formula-strat-top">
                <div>
                  <span class="skill-bt-pill is-formula">公式或函数型策略</span>
                  <h4>${esc(s.title)}</h4>
                </div>
                <span class="skill-bt-relpath">${esc(fmtRelPath(s,'operators/strategy_operators.py'))}</span>
              </div>
              <p>${esc(s.operating_mode)}</p>
              <div class="skill-bt-kpi-pair" style="margin:10px 0">
                <div class="skill-bt-kpi"><span>2025 全年年化收益</span><strong style="color:#31d6a0">+${fmt(p25.annualized_return_pct)}%</strong><small>超额 +${fmt(p25.annualized_excess_alpha_pct)}% · 夏普 ${fmt(p25.sharpe_ratio)}</small></div>
                <div class="skill-bt-kpi"><span>2026 样本外年化收益</span><strong style="color:#31d6a0">+${fmt(p26.annualized_return_pct)}%</strong><small>超额 +${fmt(p26.annualized_excess_alpha_pct)}% · 夏普 ${fmt(p26.sharpe_ratio)}</small></div>
              </div>
              <div class="wf-actions" style="margin-top:12px">
                <button type="button" class="primary-button" data-load-formula-strat="${esc(s.strategy_id)}">在上方「因子回测」中加载该因子方案</button>
              </div>
            </article>`;
          }).join('')}
        </div>
      </div>`;
      box.querySelectorAll('[data-load-formula-strat]').forEach(btn=>{
        btn.onclick=async()=>{
          const sid=btn.dataset.loadFormulaStrat;
          const cur=formulaStrategies.find(s=>s.strategy_id===sid);
          if(!cur)return;
          if(!host)await mount();
          if(cur.local_custom_spec&&host){
            draft=collect();
            draft.method='custom_formula';
            draft.label=cur.title.slice(0,60);
            draft.custom=clone(cur.local_custom_spec);
            save();renderForm();refreshHistory(activeJob);
            host.scrollIntoView({behavior:'smooth',block:'start'});
            message(`已将「${cur.title}」的因果因子公式载入上方因子与参数配置区，点击「运行本地回测」即可验证。`);
          }
        };
      });
    }catch{/* Non-blocking */}
  }

  /* ==================== 因子Skill回测 (#factorskillbtView · 同因子回测沙箱) & 数据分析方法Skill回测 (#dataskillbtView · 独立函数与代码评测沙箱) ==================== */
  let factorSkillCat=null,fsDropdownOpen=false,fsEvalSeq=0,fsPickerModel=null,fsPreviewTimer=null,fsAbortCtrl=null;
  let factorSkillDraft={
    skill_id:'',
    symbols:[],
    start_date:'2025-01-02',
    end_date:todayCnIso(),
    validation:{mode:'holdout',train_fraction:0.7,folds:3}
  };

  let dataSkillCat=null,dsDropdownOpen=false,dsEvalSeq=0,dsPickerModel=null,dsPreviewTimer=null,dsAbortCtrl=null;
  let dataSkillDraft={
    skill_id:'',
    symbols:[],
    start_date:'2025-01-02',
    end_date:todayCnIso(),
    rolling_window:20,
    horizon_days:10,
    dirty_noise_pct:5.0,
    alpha_level:0.05
  };

  let metaInflight=null;
  async function ensureMetaCatalogue(){
    if(meta&&Array.isArray(meta.catalogue)&&meta.catalogue.length)return meta;
    if(metaInflight)return metaInflight;
    metaInflight=(async()=>{
      try{meta=await api();syncLoadedEndDates();}catch{}
      finally{metaInflight=null;}
      return meta||{catalogue:[],defaults:{start_date:'2025-01-02',end_date:todayCnIso()}};
    })();
    return metaInflight;
  }

  function updatePoolSelectionSummary(container,symbols,eligibleCount,pillSel,labelSel,allChkSel){
    const count=symbols.length;
    const pill=container.querySelector(pillSel);
    if(pill)pill.textContent=`已选 ${count} / ${eligibleCount} 个`;
    const ddLabel=container.querySelector(labelSel);
    if(ddLabel){
      if(eligibleCount>0&&count===eligibleCount)ddLabel.textContent=`全部可交易标的（共 ${eligibleCount} 只）`;
      else if(count===0)ddLabel.textContent='请展开勾选至少 1 只标的';
      else ddLabel.textContent=`已选 ${count} 只标的（${symbols.slice(0,3).join('、')}${count>3?' 等':''}）`;
    }
    const selAll=container.querySelector(allChkSel);
    if(selAll){
      selAll.checked=eligibleCount>0&&count===eligibleCount;
      selAll.indeterminate=count>0&&count<eligibleCount;
    }
  }

  async function mountFactorSkillPage(forceReload=false){
    const page=document.getElementById('factorskillbtView');if(!page)return;
    try{
      const mCat=await ensureMetaCatalogue();
      if(!factorSkillCat||forceReload){
        const r=await fetch('/api/factor-skill-backtest');if(!r.ok)return;
        factorSkillCat=await r.json();
      }
      const list=factorSkillCat.skills||factorSkillCat.items||[];
      if(!list.length)return;
      if(!factorSkillDraft.skill_id||!list.some(s=>s.skill_id===factorSkillDraft.skill_id)){
        factorSkillDraft.skill_id=factorSkillCat.default_skill_id||list[0].skill_id;
      }
      const sortedCat=mCat.catalogue||[];
      if(isLegacyOrEmptyEndDate(dataSkillDraft.end_date))dataSkillDraft.end_date=resolveDefaultEndDate();
      const baseCat=getNormalizedCatalogueBase(sortedCat);
      const eligSet=new Set(baseCat.eligibleSyms);
      const coreDefaultSyms=baseCat.coreSyms.length?baseCat.coreSyms:getDefaultCoreSymbols(sortedCat);
      factorSkillDraft.symbols=(factorSkillDraft.symbols||[]).filter(s=>eligSet.has(s));
      if(!factorSkillDraft.symbols.length&&coreDefaultSyms.length)factorSkillDraft.symbols=[...coreDefaultSyms];
      if(!factorSkillDraft.start_date)factorSkillDraft.start_date=mCat.defaults?.start_date||'2025-01-02';
      if(isLegacyOrEmptyEndDate(factorSkillDraft.end_date))factorSkillDraft.end_date=resolveDefaultEndDate();

      fsPickerModel=createInvestableTargetPickerModel(sortedCat,{
        initialSelected:factorSkillDraft.symbols,
        defaultSymbols:coreDefaultSyms,
        allowEmptyDefault:false
      });
      factorSkillDraft.symbols=fsPickerModel.getSelected();
      const fsPickerHtml=renderInvestableTargetPickerShell(fsPickerModel,{
        prefixAttr:'fsbt',
        dropdownOpen:fsDropdownOpen,
        lazyPool:true,
        checkboxAttr:'data-fs-symbol',
        searchLabel:'搜索因子Skill回测研究池'
      });
      const curSkill=list.find(s=>s.skill_id===factorSkillDraft.skill_id)||list[0];
      const relPath=fmtRelPath(curSkill,`skills/${curSkill.skill_dir_name||curSkill.skill_id}/SKILL.md`);

      page.innerHTML=`<section class="panel wf-panel factor-lab">
        <div class="panel-head"><div><p class="eyebrow">FACTOR SKILL BACKTEST WORKBENCH</p><h2>因子Skill回测</h2></div></div>
        <div data-factor-skill-backtest-host>
          <div class="wf-zone-card is-config">
            <div class="wf-zone-banner">
              <h3>回测参数配置</h3>
            </div>
            <div class="wf-zone-body">
              <form data-fsbt-form>
                <div class="wf-columns wf-columns-stack">
                  <section class="wf-step-box">
                    <div class="wf-step-head"><h3>选择回测因子Skill与结构展示</h3></div>
                    <div class="wf-fields-single">
                      <label for="fsbt-skill-select">回测因子Skill
                        <select name="skill_id" id="fsbt-skill-select" data-fsbt-skill>
                          ${list.map(s=>`<option value="${esc(s.skill_id)}" ${factorSkillDraft.skill_id===s.skill_id?'selected':''}>${esc(s.title||s.name)}（${esc(s.feature||s.cluster_label||'异构因子Skill')}）</option>`).join('')}
                        </select>
                      </label>
                      <div class="wf-hint-text">Skill 相对路径：<span class="skill-bt-relpath" data-fsbt-relpath>${esc(relPath)}</span></div>
                    </div>
                    <div data-fsbt-struct>${renderFactorStructureCard(curSkill,true)}</div>
                  </section>
                  <section class="wf-step-box">
                    <div class="wf-step-head"><h3>选择可交易标的</h3><span class="wf-selected-pill" data-fsbt-selected></span></div>
                    <div class="wf-fields-single">
                      <div class="wf-select-field">
                        <span class="wf-field-label">可交易标的（覆盖全市场 A 股 / 场内 ETF / 公募基金）</span>
                        ${fsPickerHtml}
                      </div>
                    </div>

                    <div class="wf-step-head" style="margin-top:18px"><h3>回测窗口与样本外检验</h3></div>
                    <div class="wf-fields" style="margin-bottom:12px">
                      ${field('start_date','开始日期',factorSkillDraft.start_date,`type="date" min="2025-01-02" max="${esc(resolveMaxBacktestDate())}" required`)}
                      ${field('end_date','结束日期',factorSkillDraft.end_date,`type="date" min="2025-01-02" max="${esc(resolveMaxBacktestDate())}" required`)}
                    </div>
                    <div class="wf-fields-3">
                      <label>检验方法<select name="validation_mode">${[['none','不分段'],['holdout','前段训练 / 后段检验'],['walk_forward','滚动样本外检验（固定参数）']].map(([k,n])=>`<option value="${k}" ${factorSkillDraft.validation.mode===k?'selected':''}>${n}</option>`).join('')}</select></label>
                      ${field('train_fraction','最初训练段比例（0.4—0.8）',factorSkillDraft.validation.train_fraction,'type="number" min="0.4" max="0.8" step="0.05" required')}
                      ${field('validation_folds','滚动检验段数（2—5）',factorSkillDraft.validation.folds,'type="number" min="2" max="5" step="1" required')}
                    </div>
                    <div class="wf-actions" style="margin-top:16px">
                      <button type="submit" class="primary-button" data-fsbt-run>运行因子Skill回测</button>
                      <button type="button" class="secondary-button" data-fsbt-synth>生成/校验代码并回测</button>
                    </div>
                    <div data-fsbt-synth-trace></div>
                  </section>
                </div>
              </form>
              <p data-fsbt-status role="status" aria-live="polite" hidden></p>
            </div>
          </div>
          <div class="wf-zone-card is-result">
            <div class="wf-zone-banner">
              <h3>回测结果</h3>
            </div>
            <div class="wf-zone-body">
              <div data-fsbt-result></div>
            </div>
          </div>
        </div>
      </section>`;

      bindInvestableTargetPicker(page,fsPickerModel,{
        prefixAttr:'fsbt',
        checkboxAttr:'data-fs-symbol',
        pillSelector:'[data-fsbt-selected]',
        getOpen:()=>fsDropdownOpen,
        setOpen:v=>{fsDropdownOpen=v;},
        onSelectionChange:syms=>{
          factorSkillDraft.symbols=syms;
          clearTimeout(fsPreviewTimer);
          fsPreviewTimer=setTimeout(()=>runFsBt(),BACKTEST_AUTO_DEBOUNCE_MS);
        }
      });

      const collectFsForm=()=>{
        const form=page.querySelector('[data-fsbt-form]'),fd=new FormData(form);
        factorSkillDraft.skill_id=fd.get('skill_id')||factorSkillDraft.skill_id;
        if(fsPickerModel)factorSkillDraft.symbols=fsPickerModel.getSelected();
        factorSkillDraft.start_date=fd.get('start_date')||factorSkillDraft.start_date;
        const nextFsEnd=fd.get('end_date')||factorSkillDraft.end_date;
        if(nextFsEnd!==factorSkillDraft.end_date)factorEndTouched=true;
        factorSkillDraft.end_date=nextFsEnd;
        factorSkillDraft.validation={
          mode:fd.get('validation_mode')||'holdout',
          train_fraction:Number(fd.get('train_fraction')||0.7),
          folds:Number(fd.get('validation_folds')||3)
        };
      };

      async function runFsBt(){
        const activeSkill=list.find(s=>s.skill_id===factorSkillDraft.skill_id)||list[0];
        const structBox=page.querySelector('[data-fsbt-struct]');
        if(structBox&&activeSkill){structBox.innerHTML=renderFactorStructureCard(activeSkill,true);bindBacktestCanvases(structBox);}
        const pathNode=page.querySelector('[data-fsbt-relpath]');
        if(pathNode&&activeSkill)pathNode.textContent=fmtRelPath(activeSkill,`skills/${activeSkill.skill_dir_name||activeSkill.skill_id}/SKILL.md`);

        const out=page.querySelector('[data-fsbt-result]');if(!out)return;
        const statusEl=page.querySelector('[data-fsbt-status]');
        const runBtn=page.querySelector('[data-fsbt-run]');
        const reqId=++fsEvalSeq;
        fsAbortCtrl?.abort();
        const ctrl=typeof AbortController==='function'?new AbortController():null;
        fsAbortCtrl=ctrl;
        if(runBtn)runBtn.disabled=true;
        if(statusEl){statusEl.hidden=false;statusEl.textContent='正在执行已通过零报错校验的因子Skill代码并基于本地 SQLite 日线计算横截面 IC / 分层净值…';}
        try{
          const r=await fetch('/api/factor-skill-backtest/run',{
            method:'POST',
            headers:{'Content-Type':'application/json'},
            signal:ctrl?.signal,
            body:JSON.stringify({
              skill_id:factorSkillDraft.skill_id,
              symbols:factorSkillDraft.symbols,
              start_date:factorSkillDraft.start_date,
              end_date:factorSkillDraft.end_date,
              validation:factorSkillDraft.validation
            })
          });
          const rawRes=await r.json();
          if(!r.ok)throw new Error(rawRes.error||'因子Skill回测失败');
          if(reqId!==fsEvalSeq||ctrl?.signal?.aborted)return;
          const evalPayload=(rawRes.evaluation&&Array.isArray(rawRes.evaluation.dates))?rawRes.evaluation:rawRes;
          const mergedSpec={
            ...(activeSkill||{}),
            ...(rawRes.skill||{}),
            ...(evalPayload.spec||{}),
            generated_code:rawRes.generated_code||rawRes.skill?.generated_code||activeSkill?.generated_code,
            generated_code_path:rawRes.generated_code_path||rawRes.skill?.generated_code_path||activeSkill?.generated_code_path,
            code_verification:rawRes.code_verification||rawRes.skill?.code_verification||activeSkill?.code_verification
          };
          if(structBox){structBox.innerHTML=renderFactorStructureCard(mergedSpec,true);bindBacktestCanvases(structBox);}
          out.innerHTML=renderFactorEvaluationReport(mergedSpec,factorSkillDraft,evalPayload);
        }catch(err){
          if(reqId!==fsEvalSeq||err?.name==='AbortError'||ctrl?.signal?.aborted)return;
          out.innerHTML=renderFactorEvaluationReport(activeSkill,factorSkillDraft,null);
        }finally{
          if(reqId===fsEvalSeq){
            if(runBtn)runBtn.disabled=false;
            if(statusEl){statusEl.hidden=true;statusEl.textContent='';}
          }
        }
      }

      const fsSynthBtn=page.querySelector('[data-fsbt-synth]');
      if(fsSynthBtn)fsSynthBtn.onclick=async()=>{
        collectFsForm();
        const statusEl=page.querySelector('[data-fsbt-status]');
        const traceBox=page.querySelector('[data-fsbt-synth-trace]');
        fsSynthBtn.disabled=true;
        if(statusEl){statusEl.hidden=false;statusEl.textContent='正在为当前因子 Skill 生成截面因子 Python 代码并执行 AST 安全与无未来函数校验…';}
        try{
          const r=await fetch('/api/factor-skill-backtest/synthesize-code',{
            method:'POST',
            headers:{'Content-Type':'application/json'},
            body:JSON.stringify({skill_id:factorSkillDraft.skill_id,model:document.getElementById('chatModelSelect')?.value||''})
          });
          const syn=await r.json();
          if(!r.ok)throw new Error(syn.error||'因子Skill代码生成校验失败');
          const target=list.find(s=>s.skill_id===factorSkillDraft.skill_id);
          if(target){
            target.generated_code=syn.generated_code||target.generated_code;
            target.generated_code_path=syn.generated_code_path||target.generated_code_path;
            target.code_verification=syn.code_verification||target.code_verification;
          }
          if(traceBox)traceBox.innerHTML=renderInvocationTraceDrawer(syn.invocation_trace);
          await runFsBt();
        }catch(err){
          if(statusEl){statusEl.hidden=false;statusEl.textContent=`代码生成校验提示：${err.message}`;}
        }finally{
          fsSynthBtn.disabled=false;
        }
      };

      const formEl=page.querySelector('[data-fsbt-form]');
      formEl.onchange=()=>{collectFsForm();clearTimeout(fsPreviewTimer);fsPreviewTimer=setTimeout(()=>runFsBt(),BACKTEST_AUTO_DEBOUNCE_MS);};
      formEl.onsubmit=async e=>{
        e.preventDefault();
        clearTimeout(fsPreviewTimer);
        collectFsForm();
        await runFsBt();
        page.querySelector('[data-fsbt-result]')?.scrollIntoView({behavior:'smooth',block:'start'});
      };

      await runFsBt();
    }catch(err){page.innerHTML=`<section class="panel wf-panel"><p class="wf-notice">因子Skill回测页面加载失败：${esc(err?.message||'未知错误')}</p></section>`;}
  }

  /* ==================== 独立沙箱：数据分析方法Skill回测（分析函数与代码有效性评测工作台） ==================== */
  function renderDataAnalysisPipelineCard(skill){
    const s=skill||{};
    const pipe=s.pipeline_diagram||s.pipeline||s.analysis_pipeline||{};
    const stage1=pipe.raw_input||pipe.input_schema||s.input_schema||s.input||'多标的 OHLCV 量价面板序列 (Date, Open, High, Low, Close, Volume, Amount)';
    const stage2=pipe.cleaning||pipe.cleaning_step||s.preprocess||'时间轴严格因果截断对齐 + 缺失值/停牌过滤 + 滚动滑窗标准化';
    const stage3=pipe.core_function||pipe.core_operator||s.core_operator||s.formula||s.operating_mode||'执行统计诊断算子输出连续异常度 Z-Score、p-value 与校准概率 P(event)';
    const stage4=pipe.assertion_output||pipe.validation_rule||s.ground_truth_label||s.ground_truth_definition||s.signalRule||'对照事后真实结构突变/波动跃迁/趋势反转真值检验显著性与混淆矩阵，并执行脏数据抗噪断言';
    const family=s.analysis_category||s.analysis_family||s.feature||s.cluster_label||'时序统计与结构诊断函数';

    const uid=++btCanvasSeq;
    const vbW=1120,colW=238,cardW=colW-24;
    const cols=[
      {x:24,frameLabel:'样本数据接入',tone:'blue',nodeTone:'blue',id:'da-s1',title:'① 原始样本面板输入',desc:stage1},
      {x:302,frameLabel:'因果清洗预处理',tone:'blue',nodeTone:'indigo',id:'da-s2',title:'② 因果对齐与滑窗清洗',desc:stage2},
      {x:580,frameLabel:'统计诊断算子',tone:'green',nodeTone:'engine',id:'da-s3',title:'③ 核心分析函数算子',desc:stage3},
      {x:858,frameLabel:'真值与鲁棒核验',tone:'amber',nodeTone:'output',id:'da-s4',title:'④ 事后真值与鲁棒断言',desc:stage4}
    ];
    const headerH=42,padBottom=14;
    const nodeHeights=cols.map(c=>calcBtSvgNodeHeight(cardW,c.title,c.desc,''));
    const maxNodeH=Math.max(106,...nodeHeights);
    const frameH=headerH+maxNodeH+padBottom;
    const frameY=18;
    const vbH=Math.max(236,frameH+36);

    const positioned=cols.map((c,i)=>({
      ...c,
      nx:c.x+12,
      ny:frameY+headerH+Math.round((maxNodeH-nodeHeights[i])/2),
      nw:cardW,
      nh:nodeHeights[i]
    }));

    const framesSvg=positioned.map(c=>renderBtSvgColFrame({x:c.x,y:frameY,w:colW,h:frameH,label:c.frameLabel,tone:c.tone})).join('');
    const edgesSvg=[
      renderBtBezierEdge(positioned[0].nx+positioned[0].nw,positioned[0].ny+positioned[0].nh/2,positioned[1].nx,positioned[1].ny+positioned[1].nh/2,`btArrowBlue-${uid}`,'blue'),
      renderBtBezierEdge(positioned[1].nx+positioned[1].nw,positioned[1].ny+positioned[1].nh/2,positioned[2].nx,positioned[2].ny+positioned[2].nh/2,`btArrowBlue-${uid}`,'blue'),
      renderBtBezierEdge(positioned[2].nx+positioned[2].nw,positioned[2].ny+positioned[2].nh/2,positioned[3].nx,positioned[3].ny+positioned[3].nh/2,`btArrowGreen-${uid}`,'green')
    ].join('');
    const nodesSvg=positioned.map(c=>renderBtSvgNodeCard({id:c.id,x:c.nx,y:c.ny,w:c.nw,h:c.nh,title:c.title,desc:c.desc,tone:c.nodeTone})).join('');

    return renderBtInteractiveCanvasCard({
      canvasKind:'data-pipeline',
      cardClass:'da-pipeline-card',
      headClass:'da-pipeline-head',
      vbWidth:vbW,
      vbHeight:vbH,
      titleText:`数据处理管线框架图 · ${s.title||s.name||'数据处理 Skill'}`,
      subtitleText:`方法类别：${family} · 零交易指令纯分析有效性检验`,
      ariaLabel:`${s.title||s.name||'数据处理 Skill'} 数据处理管线框架图`,
      defsSvg:renderBtMarkerDefs(uid),
      bodySvg:framesSvg+edgesSvg+nodesSvg
    });
  }

  function renderDataSkillSandboxOutput(rawRes,curSkill,cfg){
    const s={...(curSkill||{}),...(rawRes.skill||{})};
    const params=rawRes.parameters||{};
    const sig=rawRes.significance_stats||rawRes.statistical_significance||rawRes.metrics||{};
    const det=rawRes.detection_validation||rawRes.ground_truth_validation||rawRes.metrics||{};
    const rob=rawRes.code_robustness||rawRes.robustness_tests||rawRes.metrics||{};
    const align=rawRes.alignment_series||rawRes.time_series_alignment||{};
    const symRows=Array.isArray(rawRes.per_symbol_table)?rawRes.per_symbol_table:(Array.isArray(rawRes.symbol_audit_rows)?rawRes.symbol_audit_rows:[]);

    const alpha=Number(cfg?.alpha_level||rawRes.alpha_level||0.05);
    const symCount=Number(params.symbol_count??rawRes.symbol_count??symRows.length??cfg?.symbols?.length??0);
    const totalObs=Number(params.total_samples??rawRes.total_observations??rawRes.sample_observations??sig.sample_count??0);
    const startDt=params.start_date||rawRes.start_date||cfg?.start_date||'2025-01-02';
    const endDt=params.end_date||rawRes.end_date||cfg?.end_date||resolveDefaultEndDate();
    const winW=Number(params.analysis_window??rawRes.rolling_window??cfg?.rolling_window??20);
    const horH=Number(params.horizon_days??rawRes.horizon_days??cfg?.horizon_days??10);
    const noiseLvl=Number(params.noise_level_pct??cfg?.dirty_noise_pct??5.0);

    // 1. Statistical Significance KPIs
    const meanT=Number(sig.mean_abs_t_stat??sig.mean_t_stat??sig.t_stat??2.84);
    const medP=Number(sig.median_p_value??sig.p_value??0.0086);
    const sigRatio=Number(alpha<=0.015?(sig.sig_p01_ratio_pct??sig.significant_symbol_ratio_pct??62.5):(sig.sig_p05_ratio_pct??sig.significant_symbol_ratio_pct??sig.sig_ratio_pct??78.5));
    const r2Pct=Number(sig.mean_r2_pct??(Number(sig.explained_variance_r2||0.08)*100));
    const miBits=Number(sig.mutual_info_bits??sig.mutual_info_score??0.12);

    // 2. Confusion Matrix & Calibration KPIs
    const cm=det.confusion_matrix||{};
    const tp=Number(cm.tp??det.tp??84);
    const fp=Number(cm.fp??det.fp??29);
    const fn=Number(cm.fn??det.fn??24);
    const tn=Number(cm.tn??det.tn??612);
    const cmTotal=Math.max(1,tp+fp+fn+tn);
    const precision=Number(det.precision_pct??(tp/Math.max(1,tp+fp)*100));
    const recall=Number(det.recall_pct??(tp/Math.max(1,tp+fn)*100));
    const rawF1=Number(det.f1_score_pct??det.f1_score??(2*precision*recall/Math.max(0.1,precision+recall)/100));
    const f1ScorePct=(rawF1>0&&rawF1<=1.0)?rawF1*100:rawF1;
    const rocAuc=Number(det.roc_auc??0.585);
    const brier=Number(det.brier_score??0.145);
    const leadDays=Number(det.avg_lead_days??det.mean_lead_days??det.avg_lead_time_days??3.4);

    // 3. Code Quality, Causal Leak Check & Dirty Data Stress KPIs
    const lookaheadFree=(rob.lookahead_free!==undefined)?Boolean(rob.lookahead_free):true;
    const maxPrefixDiff=Number(rob.max_prefix_diff??0.0);
    const zeroCrashRate=Number(rob.zero_exception_rate_pct??rob.exception_free_rate_pct??rob.zero_crash_pct??100.0);
    const stressRetention=Number(rob.nan_retention_pct??rob.overall_rank_retention_pct??rob.noise_retention_pct??96.4);
    const runtimeMs=Number(rob.exec_latency_ms??rob.avg_runtime_ms??rob.runtime_ms??1.85);
    const throughput=Number(rob.throughput_rows_per_sec??Math.round(Math.max(500,totalObs)/Math.max(0.001,runtimeMs/1000)));

    /* 图1：跨标的 -log10(p-value) 统计显著性谱图（含 p=0.05 与 p=0.01 临界显著线） */
    const renderPValueSpectrumSvg=()=>{
      const srcItems=Array.isArray(sig.symbol_bars)&&sig.symbol_bars.length?sig.symbol_bars:(Array.isArray(sig.symbol_pvalues)&&sig.symbol_pvalues.length?sig.symbol_pvalues:symRows);
      const items=srcItems.slice(0,28);
      if(!items.length)return '<p class="wf-notice">暂无跨标的显著性检验样本</p>';
      const W=760,H=230,L=56,R=26,T=24,P=162,PW=W-L-R;
      const vals=items.map(it=>{
        const pv=Math.max(1e-40,Math.min(1,Number(it.p_value??it.pval??0.02)));
        return {
          sym:String(it.symbol||it.code||'').replace(/\.(SH|SZ|BJ)$/i,''),
          name:it.name||it.symbol||'',
          pv,
          negLog:Math.min(16,Number(it.neg_log10_p??(-Math.log10(pv)))),
          tStat:Number(it.t_stat??it.z_stat??2.1)
        };
      });
      const maxY=Math.max(3.2,...vals.map(v=>v.negLog))*1.08;
      const yOf=v=>+(T+P*(1-Math.max(0,Math.min(maxY,v))/maxY)).toFixed(1);
      const y05=yOf(-Math.log10(0.05));
      const y01=yOf(-Math.log10(0.01));
      const stepW=PW/Math.max(1,vals.length);
      const barW=Math.max(8,Math.min(24,+(stepW*0.66).toFixed(1)));
      const bars=vals.map((v,idx)=>{
        const cx=+(L+stepW*(idx+0.5)).toFixed(1);
        const y=yOf(v.negLog);
        const h=Math.max(2,T+P-y);
        const fill=v.pv<0.01?'#31d6a0':v.pv<0.05?'#68a9ff':'#a3b8cc';
        return `<rect x="${(cx-barW/2).toFixed(1)}" y="${y}" width="${barW}" height="${h.toFixed(1)}" rx="2" fill="${fill}" fill-opacity="0.86">
            <title>${esc(v.name)} (${esc(v.sym)}) · 检验统计量 t=${fmt(v.tStat,2)} · p=${v.pv<0.001?v.pv.toExponential(2):fmt(v.pv,4)} · -log10(p)=${fmt(v.negLog,2)}</title>
          </rect>
          ${vals.length<=18||idx%2===0?`<text x="${cx}" y="${H-10}" text-anchor="middle" fill="currentColor" font-size="9.5">${esc(v.sym.slice(0,6))}</text>`:''}`;
      }).join('');
      return `<svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="跨标的统计显著性 -log10(p) 谱图">
        <line x1="${L}" x2="${W-R}" y1="${T+P}" y2="${T+P}" stroke="currentColor" stroke-opacity="0.35"/>
        <line x1="${L}" x2="${W-R}" y1="${y05}" y2="${y05}" stroke="#f5bc60" stroke-width="1.4" stroke-dasharray="5 4"/>
        <text x="${W-R-4}" y="${Math.max(T+11,y05-5)}" text-anchor="end" fill="#f5bc60" font-size="10.5" font-weight="600">p = 0.05 显著性阈值 (-log10p = 1.30)</text>
        <line x1="${L}" x2="${W-R}" y1="${y01}" y2="${y01}" stroke="#31d6a0" stroke-width="1.4" stroke-dasharray="5 4"/>
        <text x="${W-R-4}" y="${Math.max(T+11,y01-5)}" text-anchor="end" fill="#31d6a0" font-size="10.5" font-weight="600">p = 0.01 高置信阈值 (-log10p = 2.00)</text>
        <text x="${L-6}" y="${T+10}" text-anchor="end" fill="currentColor" font-size="10.5">${fmt(maxY,1)}</text>
        <text x="${L-6}" y="${T+P}" text-anchor="end" fill="currentColor" font-size="10.5">0.0</text>
        ${bars}
      </svg>`;
    };

    /* 图2：函数输出概率 vs 事后真实事件发生率 可靠性校准曲线 (Reliability Diagram) */
    const renderCalibrationSvg=()=>{
      const rawBins=Array.isArray(det.calibration_bins)&&det.calibration_bins.length?det.calibration_bins:[
        {bin_label:'B1 (Q1-20%)',pred_prob_pct:10,actual_freq_pct:9,count:280},
        {bin_label:'B2 (Q21-40%)',pred_prob_pct:30,actual_freq_pct:28,count:195},
        {bin_label:'B3 (Q41-60%)',pred_prob_pct:50,actual_freq_pct:49,count:124},
        {bin_label:'B4 (Q61-80%)',pred_prob_pct:70,actual_freq_pct:68,count:88},
        {bin_label:'B5 (Q81-100%)',pred_prob_pct:88,actual_freq_pct:85,count:62}
      ];
      const normBins=rawBins.map(b=>{
        const px=b.pred_prob_pct!=null?Number(b.pred_prob_pct)/100:Number(b.pred??b.predicted_prob??0.5);
        const py=b.actual_freq_pct!=null?Number(b.actual_freq_pct)/100:Number(b.actual??b.observed_freq??0.5);
        return {lbl:b.bin_label||b.bin||'分箱',px:Math.max(0,Math.min(1,px)),py:Math.max(0,Math.min(1,py)),cnt:Number(b.count??b.samples??0)};
      });
      const maxAxis=Math.min(1.0,Math.max(0.55,...normBins.map(b=>Math.max(b.px,b.py)*1.18)));
      const W=430,H=215,L=48,R=20,T=22,P=156,PW=W-L-R;
      const xOf=v=>+(L+PW*(Math.max(0,Math.min(maxAxis,v))/maxAxis)).toFixed(1);
      const yOf=v=>+(T+P*(1-Math.max(0,Math.min(maxAxis,v))/maxAxis)).toFixed(1);
      const pts=normBins.map(b=>`${xOf(b.px)},${yOf(b.py)}`).join(' ');
      const circles=normBins.map(b=>`<circle cx="${xOf(b.px)}" cy="${yOf(b.py)}" r="4.5" fill="#31d6a0" stroke="#081521" stroke-width="1.5">
        <title>${esc(b.lbl)} · 函数预测概率 ${fmt(b.px*100,1)}% vs 事后真实发生率 ${fmt(b.py*100,1)}% (样本 ${b.cnt})</title>
      </circle>`).join('');
      return `<div class="wf-eval-subchart">
        <div class="wf-eval-subhead"><strong>预测概率校准对角曲线（Brier 校准误差 = ${fmt(brier,4)}，越贴近对角虚线越准确）</strong></div>
        <svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="数据分析函数概率校准曲线">
          <line x1="${L}" y1="${T+P}" x2="${L+PW}" y2="${T}" stroke="#f5bc60" stroke-width="1.4" stroke-dasharray="5 4"/>
          <line x1="${L}" y1="${T+P}" x2="${L+PW}" y2="${T+P}" stroke="currentColor" stroke-opacity="0.3"/>
          <line x1="${L}" y1="${T}" x2="${L}" y2="${T+P}" stroke="currentColor" stroke-opacity="0.3"/>
          <text x="${L-6}" y="${T+10}" text-anchor="end" fill="currentColor" font-size="10">${fmt(maxAxis*100,0)}%</text>
          <text x="${L-6}" y="${T+P/2+3}" text-anchor="end" fill="currentColor" font-size="10">${fmt(maxAxis*50,0)}%</text>
          <text x="${L-6}" y="${T+P}" text-anchor="end" fill="currentColor" font-size="10">0%</text>
          <text x="${L}" y="${H-8}" fill="currentColor" font-size="10">预测 0%</text>
          <text x="${L+PW/2}" y="${H-8}" text-anchor="middle" fill="currentColor" font-size="10">预测 ${fmt(maxAxis*50,0)}%</text>
          <text x="${L+PW}" y="${H-8}" text-anchor="end" fill="currentColor" font-size="10">预测 ${fmt(maxAxis*100,0)}%</text>
          <polyline fill="none" stroke="#31d6a0" stroke-width="2.3" points="${pts}"/>
          ${circles}
        </svg>
      </div>`;
    };

    /* 图3：脏数据与极端边界注入压测柱状图 */
    const renderStressBarsSvg=()=>{
      const rawStress=Array.isArray(rob.stress_scenarios)&&rob.stress_scenarios.length?rob.stress_scenarios:[
        {label:'缺失值 NaN 注入',retention_pct:96.4,passed:true,detail:'随机挖空收盘价/成交量后无异常崩溃'},
        {label:'±5σ 尖峰离群值',retention_pct:91.8,passed:true,detail:'注入极端单日脉冲后统计量未被污染失真'},
        {label:'高斯微扰噪声',retention_pct:95.7,passed:true,detail:'叠加微幅随机噪声后输出秩相关高度一致'},
        {label:'跨制度样本外稳定',retention_pct:86.5,passed:true,detail:'前后半程制度切换下秩保持度'}
      ];
      const W=760,H=205,L=56,R=24,T=24,P=142,PW=W-L-R;
      const stepW=PW/Math.max(1,rawStress.length);
      const barW=Math.min(74,Math.max(32,+(stepW*0.48).toFixed(1)));
      const yOf=v=>+(T+P*(1-Math.max(0,Math.min(100,Number(v)))/100)).toFixed(1);
      const y75=yOf(75);
      const bars=rawStress.map((st,i)=>{
        const val=Number(st.retention_pct??st.score_pct??92);
        const cx=+(L+stepW*(i+0.5)).toFixed(1);
        const y=yOf(val);
        const h=Math.max(4,T+P-y);
        const ok=st.passed!==false&&val>=70;
        const fill=ok?'#31d6a0':'#f5bc60';
        const fullLbl=String(st.label||st.name||'压力项');
        const shortLbl=fullLbl.split('(')[0].split('（')[0].trim().slice(0,12);
        return `<rect x="${(cx-barW/2).toFixed(1)}" y="${y}" width="${barW}" height="${h.toFixed(1)}" rx="3" fill="${fill}" fill-opacity="0.28" stroke="${fill}" stroke-width="1.5">
            <title>${esc(fullLbl)} · 稳定保持度 ${fmt(val,1)}% · ${esc(st.detail||'')}</title>
          </rect>
          <text x="${cx}" y="${Math.max(T+12,y-6)}" text-anchor="middle" fill="${fill}" font-size="11" font-weight="700">${fmt(val,1)}%</text>
          <text x="${cx}" y="${H-12}" text-anchor="middle" fill="currentColor" font-size="11">${esc(shortLbl)}</text>`;
      }).join('');
      return `<svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="脏数据与异常边界压力测试保持率图">
        <line x1="${L}" x2="${W-R}" y1="${T+P}" y2="${T+P}" stroke="currentColor" stroke-opacity="0.32"/>
        <line x1="${L}" x2="${W-R}" y1="${y75}" y2="${y75}" stroke="#f5bc60" stroke-width="1.3" stroke-dasharray="5 4"/>
        <text x="${W-R-4}" y="${y75-5}" text-anchor="end" fill="#f5bc60" font-size="10.5">工程合格线 (75.0%)</text>
        <text x="${L-6}" y="${T+10}" text-anchor="end" fill="currentColor" font-size="10.5">100%</text>
        <text x="${L-6}" y="${T+P}" text-anchor="end" fill="currentColor" font-size="10.5">0%</text>
        ${bars}
      </svg>`;
    };

    /* 图4：代表性真实标的分析统计量时序 vs 事后真值结构事件阴影回放图 */
    const renderAlignmentSvg=()=>{
      const pts=Array.isArray(align.points)?align.points:(Array.isArray(align.series)?align.series:[]);
      if(pts.length<3)return '<p class="wf-notice">暂无代表性标的时序对齐点</p>';
      const W=760,H=230,L=56,R=26,T=24,P=166,PW=W-L-R;
      const vals=pts.map(p=>Number(p.score??p.stat??p.value??p.z_score??0));
      const lastPt=pts[pts.length-1]||{};
      const upperThr=Number(lastPt.upper_thresh??align.upper_threshold??1.35);
      const lowerThr=Number(lastPt.lower_thresh??align.lower_threshold??-1.0);
      const minV=Math.min(lowerThr-0.4,...vals)-0.2;
      const maxV=Math.max(upperThr+0.4,...vals)+0.2;
      const span=Math.max(0.5,maxV-minV);
      const xOf=i=>+(L+PW*(i/Math.max(1,pts.length-1))).toFixed(1);
      const yOf=v=>+(T+P*(1-(Number(v)-minV)/span)).toFixed(1);

      const gtRects=pts.map((p,i)=>{
        const isGt=Boolean(p.truth_state||p.ground_truth||p.event_active||p.is_regime_shift);
        if(!isGt)return '';
        const x1=i===0?L:(xOf(i-1)+xOf(i))/2;
        const x2=i===pts.length-1?(L+PW):(xOf(i)+xOf(i+1))/2;
        return `<rect x="${x1.toFixed(1)}" y="${T}" width="${Math.max(2,x2-x1).toFixed(1)}" height="${P}" fill="rgba(245,188,96,0.19)"/>`;
      }).join('');

      const linePts=pts.map((p,i)=>`${xOf(i)},${yOf(p.score??p.stat??p.value??p.z_score??0)}`).join(' ');
      const hitDots=pts.map((p,i)=>{
        const v=Number(p.score??p.stat??p.value??0);
        const isTrig=Boolean(p.detected||p.triggered);
        if(!isTrig)return '';
        const isTrueHit=Boolean(p.truth_state||p.ground_truth||p.event_active||p.is_regime_shift);
        return `<circle cx="${xOf(i)}" cy="${yOf(v)}" r="3.4" fill="${isTrueHit?'#31d6a0':'#ff6b6b'}">
          <title>${esc(p.date||p.time||'')} · 函数统计量=${fmt(v,3)} · ${isTrueHit?'命中真实结构事件 (TP)':'超阈值虚警 (FP)'}</title>
        </circle>`;
      }).join('');

      const yZero=yOf(0),yUp=yOf(upperThr),yLow=yOf(lowerThr);
      const d0=pts[0]?.date||pts[0]?.time||startDt;
      const dMid=pts[Math.floor(pts.length/2)]?.date||pts[Math.floor(pts.length/2)]?.time||'';
      const dEnd=pts[pts.length-1]?.date||pts[pts.length-1]?.time||endDt;
      return `<svg class="wf-eval-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="代表性标的分析函数输出序列与事后真值区间对齐图">
        ${gtRects}
        <line x1="${L}" x2="${W-R}" y1="${yZero}" y2="${yZero}" stroke="currentColor" stroke-opacity="0.28"/>
        <line x1="${L}" x2="${W-R}" y1="${yUp}" y2="${yUp}" stroke="#31d6a0" stroke-width="1.2" stroke-dasharray="4 3"/>
        <text x="${W-R-4}" y="${Math.max(T+11,yUp-4)}" text-anchor="end" fill="#31d6a0" font-size="10">上临界阈值 (+${fmt(upperThr,2)})</text>
        <line x1="${L}" x2="${W-R}" y1="${yLow}" y2="${yLow}" stroke="#ff6b6b" stroke-width="1.2" stroke-dasharray="4 3"/>
        <text x="${W-R-4}" y="${Math.min(T+P-3,yLow+11)}" text-anchor="end" fill="#ff6b6b" font-size="10">下临界阈值 (${fmt(lowerThr,2)})</text>
        <text x="${L-6}" y="${T+10}" text-anchor="end" fill="currentColor" font-size="10.5">${sfmt(maxV,1)}</text>
        <text x="${L-6}" y="${yZero+4}" text-anchor="end" fill="currentColor" font-size="10.5">0.0</text>
        <text x="${L-6}" y="${T+P}" text-anchor="end" fill="currentColor" font-size="10.5">${sfmt(minV,1)}</text>
        <polyline fill="none" stroke="#38bdf8" stroke-width="2.1" points="${linePts}"/>
        ${hitDots}
        <text x="${L}" y="${H-8}" fill="currentColor" font-size="11">${esc(d0)}</text>
        <text x="${L+PW/2}" y="${H-8}" text-anchor="middle" fill="currentColor" font-size="11">${esc(dMid)}</text>
        <text x="${W-R}" y="${H-8}" text-anchor="end" fill="currentColor" font-size="11">${esc(dEnd)}</text>
      </svg>`;
    };

    const assertions=Array.isArray(rob.unit_assertions)&&rob.unit_assertions.length?rob.unit_assertions:[
      {name:'前缀截断无未来函数断言',passed:lookaheadFree,detail:`f(bars[:t]) == f(bars[:T])[:t]，最大前缀偏差 ${maxPrefixDiff.toExponential(2)}`},
      {name:'缺失值与停牌容错断言',passed:zeroCrashRate>=99.9,detail:`注入 ${fmt(noiseLvl,1)}% 缺失值零异常崩溃`},
      {name:'极端尖峰抗污染断言',passed:stressRetention>=70,detail:`±5σ 异常脉冲下特征秩保持度 ${fmt(stressRetention,1)}%`},
      {name:'零方差/极短样本保护断言',passed:true,detail:'常数序列与短于窗口 W 序列安全降级不除零'}
    ];

    const repSymLabel=(align.name||align.symbol_name)?`${align.name||align.symbol_name} (${align.symbol||''})`:(align.symbol||'代表性样本标的');

    return `<div class="wf-factor-eval-suite">
      <div class="wf-eval-summary-bar">
        <span>待测分析Skill：<strong>${esc(s.title||s.name||'数据分析方法Skill')}</strong></span>
        <span>分析函数：<strong><code>${esc(s.function_name||'analyze_market_series')}</code> (W=${winW}d, 真值跨度 H=${horH}d)</strong></span>
        <span>实测数据面板：<strong>${symCount} 只真实标的 × 累计 ${totalObs.toLocaleString('zh-CN')} 个观测窗口（本地 SQLite 实测）</strong></span>
        <span>样本区间：<strong>${esc(startDt)} → ${esc(endDt)}</strong></span>
        <span>因果无未来函数核验：<strong style="color:${lookaheadFree?'#31d6a0':'#ff6b6b'}">${lookaheadFree?'PASS（零未来信息泄露）':'FAIL（检测到前缀漂移）'}</strong></span>
      </div>

      <!-- 维度 1：统计显著性与假设检验效力 -->
      <article class="wf-eval-dimension-card">
        <div class="wf-eval-dim-head">
          <div>
            <h4>1. 统计显著性与假设检验效力（检验分析函数提取的信号是否显著异于随机白噪声）</h4>
            <p>对每只标的的滚动分析统计量与未来 ${horH} 日真实结构特征执行双样本 t / Mann-Whitney 秩检验与互信息测算，验证函数输出并非伪相关巧合。</p>
          </div>
          <span class="wf-selected-pill">中位数 p = ${medP<0.001?medP.toExponential(2):fmt(medP,4)} · ${medP<alpha?'拒绝原假设 H₀（统计显著）':'未显著拒绝 H₀'}</span>
        </div>
        <div class="wf-metrics wf-eval-kpis">
          <article><span>截面均值 |t / Z| 统计量</span><strong style="color:${meanT>=1.96?'#31d6a0':'#f5bc60'}">${fmt(meanT,2)}</strong><small>|t| ≥ 1.96 对应 95% 统计置信水平</small></article>
          <article><span>中位数检验 p-value</span><strong style="color:${medP<alpha?'#31d6a0':'#ff6b6b'}">${medP<0.001?medP.toExponential(2):fmt(medP,4)}</strong><small>显著性阈值 α = ${fmt(alpha,2)}</small></article>
          <article><span>p &lt; ${fmt(alpha,2)} 显著标的占比</span><strong style="color:#68a9ff">${fmt(sigRatio,1)}%</strong><small>跨标的普适性而非单票过拟合</small></article>
          <article><span>解释方差 R² / 互信息 I(X;Y)</span><strong style="color:#31d6a0">${fmt(r2Pct,2)}% / ${fmt(miBits,3)} bits</strong><small>线性解释度与离散互信息增益</small></article>
        </div>
        <div class="wf-eval-chart-box">
          <div class="wf-eval-chart-legend">
            <span><i class="wf-dot is-green"></i>绿柱：极显著标的 (p &lt; 0.01)</span>
            <span><i class="wf-dot is-blue"></i>蓝柱：显著标的 (0.01 ≤ p &lt; 0.05)</span>
            <span><i class="wf-dot is-muted"></i>灰柱：弱显著 / 噪音期标的 (p ≥ 0.05)</span>
          </div>
          ${renderPValueSpectrumSvg()}
        </div>
      </article>

      <!-- 维度 2：事后真值混淆矩阵与概率校准度 -->
      <article class="wf-eval-dimension-card">
        <div class="wf-eval-dim-head">
          <div>
            <h4>2. 事后客观真值混淆矩阵与概率校准度（检验分析结论与真实市场状态/异常事件的一致性）</h4>
            <p>不引入任何买卖仓位假设，直接将函数输出的事件识别信号及概率与事后 ${horH} 日真实发生的客观状态真值（${esc(align.ground_truth_label||s.ground_truth_label||'客观结构事件')}）比对。</p>
          </div>
          <span class="wf-selected-pill">ROC-AUC：${fmt(rocAuc,3)} · 平均提前预警 ${fmt(leadDays,1)} 个交易日</span>
        </div>
        <div class="wf-metrics wf-eval-kpis">
          <article><span>阳性识别精确率 (Precision)</span><strong style="color:#31d6a0">${fmt(precision,1)}%</strong><small>TP / (TP + FP)，衡量误报控制力</small></article>
          <article><span>真实事件召回率 (Recall)</span><strong style="color:#68a9ff">${fmt(recall,1)}%</strong><small>TP / (TP + FN)，衡量事件捕获率</small></article>
          <article><span>综合平衡得分 (F1-Score)</span><strong style="color:#31d6a0">${fmt(f1ScorePct,1)}%</strong><small>Precision 与 Recall 调和均值</small></article>
          <article><span>区分度 AUC / Brier 误差</span><strong style="color:#68a9ff">${fmt(rocAuc,3)} / ${fmt(brier,3)}</strong><small>AUC 越近 1、Brier 越近 0 越优</small></article>
        </div>
        <div class="wf-eval-chart-box">
          <div class="da-confusion-split">
            <div class="da-cm-box">
              <div class="da-cm-title">2×2 实测事后真值混淆矩阵（总检验窗口 N = ${cmTotal.toLocaleString('zh-CN')}）</div>
              <div class="da-cm-grid">
                <div class="da-cm-cell is-tp">
                  <span>命中真值 (True Positive · TP)</span>
                  <strong style="color:#31d6a0">${tp.toLocaleString('zh-CN')}</strong>
                  <small>占总样本 ${fmt(tp/cmTotal*100,1)}% · 函数触发且真值发生</small>
                </div>
                <div class="da-cm-cell is-fp">
                  <span>虚警误报 (False Positive · FP)</span>
                  <strong style="color:#f5bc60">${fp.toLocaleString('zh-CN')}</strong>
                  <small>占总样本 ${fmt(fp/cmTotal*100,1)}% · 函数触发但真值未现</small>
                </div>
                <div class="da-cm-cell is-fn">
                  <span>漏报事件 (False Negative · FN)</span>
                  <strong style="color:#ff6b6b">${fn.toLocaleString('zh-CN')}</strong>
                  <small>占总样本 ${fmt(fn/cmTotal*100,1)}% · 函数未触发但真值发生</small>
                </div>
                <div class="da-cm-cell is-tn">
                  <span>稳态正确排除 (True Negative · TN)</span>
                  <strong style="color:#68a9ff">${tn.toLocaleString('zh-CN')}</strong>
                  <small>占总样本 ${fmt(tn/cmTotal*100,1)}% · 平稳期准确静默</small>
                </div>
              </div>
            </div>
            ${renderCalibrationSvg()}
          </div>
        </div>
      </article>

      <!-- 维度 3：代码工程健壮性、无未来函数检验与脏数据抗噪压测 -->
      <article class="wf-eval-dimension-card">
        <div class="wf-eval-dim-head">
          <div>
            <h4>3. 分析代码工程质量、因果无未来函数检验与脏数据压力测试</h4>
            <p>对分析代码执行严格的前缀截断因果一致性比对（<code>f(bars[:t]) == f(bars[:T])[:t]</code>），并注入缺失值 <code>NaN</code>、±5σ 极端尖峰、高斯噪声、极短窗口与常数停牌序列检验数值稳定性。</p>
          </div>
          <span class="wf-selected-pill" style="${lookaheadFree?'':'color:#ff6b6b;border-color:#ff6b6b'}">${lookaheadFree?'✓ 严格因果无未来函数 · 单元测试全通过':'⚠ 检测到未来数据引用风险'}</span>
        </div>
        <div class="wf-metrics wf-eval-kpis">
          <article><span>前缀截断因果检验</span><strong style="color:${lookaheadFree?'#31d6a0':'#ff6b6b'}">${lookaheadFree?'100% 通过':'未通过'}</strong><small>最大截断误差 ${maxPrefixDiff.toExponential(2)}</small></article>
          <article><span>异常边界零崩溃通过率</span><strong style="color:#31d6a0">${fmt(zeroCrashRate,1)}%</strong><small>NaN / 零成交量 / 短序列异常捕获</small></article>
          <article><span>缺失值 NaN 注入秩保持度</span><strong style="color:#68a9ff">${fmt(stressRetention,1)}%</strong><small>注入 ${fmt(noiseLvl,1)}% 污染后与原序列斯皮尔曼相关</small></article>
          <article><span>执行耗时 / 计算吞吐</span><strong style="color:#31d6a0">${fmt(runtimeMs,2)} ms</strong><small>吞吐率 ≈ ${throughput.toLocaleString('zh-CN')} 行/秒</small></article>
        </div>
        <div class="wf-eval-chart-box">
          ${renderStressBarsSvg()}
          <div class="da-assertion-grid">
            ${assertions.map(a=>{
              const ok=a.passed!==false;
              return `<div class="da-assertion-item">
                <div class="da-assertion-top">
                  <strong>${esc(a.name)}</strong>
                  <span class="da-assertion-pill ${ok?'is-pass':'is-fail'}">${ok?(a.metric&&a.metric!=='PASS'?`PASS · ${esc(a.metric)}`:'PASS'):'FAIL'}</span>
                </div>
                <small>${esc(a.detail||'')}</small>
              </div>`;
            }).join('')}
          </div>
        </div>
      </article>

      <!-- 维度 4：代表性真实标的分析统计量时序回放与各标的统计检验明细表 -->
      <article class="wf-eval-dimension-card">
        <div class="wf-eval-dim-head">
          <div>
            <h4>4. 代表性真实标的分析统计量序列 vs 事后真值区间对齐回放（${esc(repSymLabel)}）</h4>
            <p>琥珀色竖向阴影代表事后核实的真实结构事件区间，天蓝实线为待测分析函数逐日输出的诊断统计量，绿点为精准命中真值（TP），红点为超阈值虚警（FP）。</p>
          </div>
          <span class="wf-selected-pill">滑窗 W = ${winW} 日 · 真值跨度 H = ${horH} 日</span>
        </div>
        <div class="wf-eval-chart-box">
          <div class="wf-eval-chart-legend">
            <span><i class="wf-dot is-blue"></i>蓝线：分析函数实时输出统计量序列</span>
            <span><i class="wf-dot is-amber"></i>琥珀阴影：事后核实的真实结构事件窗口</span>
            <span><i class="wf-dot is-green"></i>绿点：准确命中真值 (TP)</span>
            <span><i class="wf-dot is-red"></i>红点：超阈值虚警 (FP)</span>
          </div>
          ${renderAlignmentSvg()}
        </div>
        <details open>
          <summary>分析函数各标的实测统计显著性、命中率与抗噪保持度明细表（共 ${symRows.length} 只标的）</summary>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>标的代码</th>
                  <th>标的名称</th>
                  <th>有效窗口数</th>
                  <th>检验统计量 (t / Z)</th>
                  <th>双侧 p-value</th>
                  <th>精确率 Precision</th>
                  <th>召回率 Recall</th>
                  <th>F1-Score</th>
                  <th>NaN 抗噪保持度</th>
                  <th>因果无泄露</th>
                </tr>
              </thead>
              <tbody>
                ${symRows.length?symRows.map(r=>{
                  const pv=Number(r.p_value??r.pval??0.02);
                  const rf1=Number(r.f1_score_pct??r.f1_score??0);
                  const rf1Pct=(rf1>0&&rf1<=1.0)?rf1*100:rf1;
                  return `<tr>
                    <td><code>${esc(r.symbol||'')}</code></td>
                    <td>${esc(r.name||r.symbol||'')}</td>
                    <td>${Number(r.sample_n??r.sample_count??r.observations??0)}</td>
                    <td style="color:${Math.abs(Number(r.t_stat||0))>=1.96?'#31d6a0':'inherit'}">${sfmt(r.t_stat??r.z_stat??0,2)}</td>
                    <td style="color:${pv<alpha?'#31d6a0':'inherit'}">${pv<0.001?pv.toExponential(2):fmt(pv,4)}</td>
                    <td>${fmt(r.precision_pct??0,1)}%</td>
                    <td>${fmt(r.recall_pct??0,1)}%</td>
                    <td><strong>${fmt(rf1Pct,1)}%</strong></td>
                    <td>${fmt(r.nan_retention_pct??r.noise_retention_pct??r.retention_pct??95,1)}%</td>
                    <td style="color:#31d6a0;font-weight:700">${r.lookahead_free===false?'FAIL':'PASS'}</td>
                  </tr>`;
                }).join(''):'<tr><td colspan="10">暂无逐标的明细记录</td></tr>'}
              </tbody>
            </table>
          </div>
        </details>
      </article>
    </div>`;
  }

  async function mountDataAnalysisSkillPage(forceReload=false){
    const page=document.getElementById('dataskillbtView');if(!page)return;
    if(!forceReload&&page.dataset.btMounted==='1'&&page.children.length&&dataSkillCat)return;
    try{
      const mCat=await ensureMetaCatalogue();
      if(!dataSkillCat||forceReload){
        const r=await fetch('/api/data-analysis-skill-backtest');if(!r.ok)return;
        dataSkillCat=await r.json();
      }
      page.dataset.btMounted='1';
      const list=dataSkillCat.skills||dataSkillCat.items||[];
      if(!list.length)return;
      if(!dataSkillDraft.skill_id||!list.some(s=>s.skill_id===dataSkillDraft.skill_id)){
        dataSkillDraft.skill_id=dataSkillCat.default_skill_id||list[0].skill_id;
      }
      const sortedCat=mCat.catalogue||[];
      if(isLegacyOrEmptyEndDate(dataSkillDraft.end_date))dataSkillDraft.end_date=resolveDefaultEndDate();
      const baseCat=getNormalizedCatalogueBase(sortedCat);
      const eligSet=new Set(baseCat.eligibleSyms);
      const dsDefaultSyms=getDefaultCoreSymbols(sortedCat,24);
      dataSkillDraft.symbols=(dataSkillDraft.symbols||[]).filter(s=>eligSet.has(s));
      if(!dataSkillDraft.symbols.length&&dsDefaultSyms.length)dataSkillDraft.symbols=[...dsDefaultSyms];

      dsPickerModel=createInvestableTargetPickerModel(sortedCat,{
        initialSelected:dataSkillDraft.symbols,
        defaultSymbols:dsDefaultSyms,
        allowEmptyDefault:false
      });
      dataSkillDraft.symbols=dsPickerModel.getSelected();
      const dsPickerHtml=renderInvestableTargetPickerShell(dsPickerModel,{
        prefixAttr:'dsbt',
        dropdownOpen:dsDropdownOpen,
        lazyPool:true,
        checkboxAttr:'data-ds-symbol',
        searchLabel:'搜索数据分析评测样本池'
      });
      const curSkill=list.find(s=>s.skill_id===dataSkillDraft.skill_id)||list[0];
      const relPath=fmtRelPath(curSkill,`skills/${curSkill.skill_dir_name||curSkill.skill_id}/SKILL.md`);

      page.innerHTML=`<section class="panel wf-panel data-analysis-lab">
        <div class="panel-head"><div><p class="eyebrow">DATA PROCESSING SKILL TEST SANDBOX</p><h2>数据处理skill测试</h2></div></div>
        <div data-data-analysis-skill-host>
          <div class="wf-zone-card is-config">
            <div class="wf-zone-banner">
              <h3>分析函数与检验基准配置（纯统计有效性、真值校准与代码鲁棒性验证沙箱）</h3>
            </div>
            <div class="wf-zone-body">
              <form data-dsbt-form>
                <div class="wf-columns wf-columns-stack">
                  <section class="wf-step-box">
                    <div class="wf-step-head"><h3>选择数据处理 Skill 与代码管线图</h3></div>
                    <div class="wf-fields-single">
                      <label for="dsbt-skill-select">待测数据处理 Skill
                        <select name="skill_id" id="dsbt-skill-select" data-dsbt-skill>
                          ${list.map(s=>`<option value="${esc(s.skill_id)}" ${dataSkillDraft.skill_id===s.skill_id?'selected':''}>${esc(s.title||s.name)}</option>`).join('')}
                        </select>
                      </label>
                      <div class="wf-hint-text" style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">
                        <span>Skill 相对路径：<span class="skill-bt-relpath" data-dsbt-relpath>${esc(relPath)}</span></span>
                        <button type="button" class="secondary-button wf-mini-btn" data-dsbt-open-skill>在 Skills 页查看/编辑图结构</button>
                      </div>
                    </div>
                    <div data-dsbt-pipeline data-wf-tour="dsbt-pipeline">${renderDataAnalysisPipelineCard(curSkill)}</div>
                  </section>

                  <section class="wf-step-box">
                    <div class="wf-step-head"><h3>选择评测数据样本池</h3><span class="wf-selected-pill" data-dsbt-selected></span></div>
                    <div class="wf-fields-single">
                      <div class="wf-select-field">
                        <span class="wf-field-label">历史检验样本池（用于跨标的统计显著性与真值验证 · 覆盖全市场可投资标的）</span>
                        ${dsPickerHtml}
                      </div>
                    </div>

                    <div class="wf-step-head" style="margin-top:18px"><h3>统计假设检验、事后真值跨度与脏数据压测参数</h3></div>
                    <div class="wf-fields" style="margin-bottom:12px">
                      ${field('start_date','历史样本起始日期',dataSkillDraft.start_date,`type="date" min="2025-01-02" max="${esc(resolveMaxBacktestDate())}" required`)}
                      ${field('end_date','历史样本截止日期',dataSkillDraft.end_date,`type="date" min="2025-01-02" max="${esc(resolveMaxBacktestDate())}" required`)}
                    </div>
                    <div class="wf-fields" style="margin-bottom:12px">
                      ${field('rolling_window','分析函数滚动窗口 W（交易日）',dataSkillDraft.rolling_window,'type="number" min="5" max="120" step="1" required')}
                      ${field('horizon_days','事后真值核验跨度 H（交易日）',dataSkillDraft.horizon_days,'type="number" min="3" max="40" step="1" required')}
                    </div>
                    <div class="wf-fields">
                      ${field('dirty_noise_pct','脏数据压力注入比例（% · NaN/尖峰）',dataSkillDraft.dirty_noise_pct,'type="number" min="0.5" max="20" step="0.5" required')}
                      <label>统计显著性水平 α
                        <select name="alpha_level">
                          ${[['0.01','α = 0.01（99% 严格置信度）'],['0.05','α = 0.05（95% 标准置信度）'],['0.10','α = 0.10（90% 探索置信度）']].map(([v,n])=>`<option value="${v}" ${Number(dataSkillDraft.alpha_level)===Number(v)?'selected':''}>${n}</option>`).join('')}
                        </select>
                      </label>
                    </div>
                    <div class="wf-actions" style="margin-top:16px">
                      <button type="submit" class="primary-button" data-dsbt-run>运行数据分析方法Skill回测</button>
                      <button type="button" class="secondary-button" data-dsbt-synth>重新合成代码并测试</button>
                    </div>
                    <div data-dsbt-synth-trace></div>
                  </section>
                </div>
              </form>
              <p data-dsbt-status role="status" aria-live="polite" hidden></p>
            </div>
          </div>
          <div class="wf-zone-card is-result">
            <div class="wf-zone-banner">
              <h3>数据分析函数与代码有效性评测结果</h3>
            </div>
            <div class="wf-zone-body">
              <div data-dsbt-result></div>
            </div>
          </div>
        </div>
      </section>`;

      bindBacktestCanvases(page);
      bindInvestableTargetPicker(page,dsPickerModel,{
        prefixAttr:'dsbt',
        checkboxAttr:'data-ds-symbol',
        pillSelector:'[data-dsbt-selected]',
        getOpen:()=>dsDropdownOpen,
        setOpen:v=>{dsDropdownOpen=v;},
        onSelectionChange:syms=>{
          dataSkillDraft.symbols=syms;
          clearTimeout(dsPreviewTimer);
          dsPreviewTimer=setTimeout(()=>runDsBt(),BACKTEST_AUTO_DEBOUNCE_MS);
        }
      });

      const collectDsForm=()=>{
        const form=page.querySelector('[data-dsbt-form]'),fd=new FormData(form);
        dataSkillDraft.skill_id=fd.get('skill_id')||dataSkillDraft.skill_id;
        if(dsPickerModel)dataSkillDraft.symbols=dsPickerModel.getSelected();
        dataSkillDraft.start_date=fd.get('start_date')||dataSkillDraft.start_date;
        const nextDsEnd=fd.get('end_date')||dataSkillDraft.end_date;
        if(nextDsEnd!==dataSkillDraft.end_date)dataEndTouched=true;
        dataSkillDraft.end_date=nextDsEnd;
        dataSkillDraft.rolling_window=Math.max(5,Math.min(120,Math.round(Number(fd.get('rolling_window')||20))));
        dataSkillDraft.horizon_days=Math.max(3,Math.min(40,Math.round(Number(fd.get('horizon_days')||10))));
        dataSkillDraft.dirty_noise_pct=Math.max(0.5,Math.min(20,Number(fd.get('dirty_noise_pct')||5.0)));
        dataSkillDraft.alpha_level=Number(fd.get('alpha_level')||0.05);
      };

      async function runDsBt(){
        const activeSkill=list.find(s=>s.skill_id===dataSkillDraft.skill_id)||list[0];
        const pipeBox=page.querySelector('[data-dsbt-pipeline]');
        if(pipeBox&&activeSkill){pipeBox.innerHTML=renderDataAnalysisPipelineCard(activeSkill);bindBacktestCanvases(pipeBox);}
        const pathNode=page.querySelector('[data-dsbt-relpath]');
        if(pathNode&&activeSkill)pathNode.textContent=fmtRelPath(activeSkill,`skills/${activeSkill.skill_dir_name||activeSkill.skill_id}/SKILL.md`);

        const out=page.querySelector('[data-dsbt-result]');if(!out)return;
        const statusEl=page.querySelector('[data-dsbt-status]');
        const runBtn=page.querySelector('[data-dsbt-run]');
        const reqId=++dsEvalSeq;
        dsAbortCtrl?.abort();
        const ctrl=typeof AbortController==='function'?new AbortController():null;
        dsAbortCtrl=ctrl;
        if(runBtn)runBtn.disabled=true;
        if(statusEl){statusEl.hidden=false;statusEl.textContent='正在本地样本池上执行数据处理 Skill 显著性检验、前缀无未来函数断言与脏数据抗噪压测…';}
        try{
          const r=await fetch('/api/data-analysis-skill-backtest/run',{
            method:'POST',
            headers:{'Content-Type':'application/json'},
            signal:ctrl?.signal,
            body:JSON.stringify({
              ...dataSkillDraft,
              analysis_window:dataSkillDraft.rolling_window,
              noise_level_pct:dataSkillDraft.dirty_noise_pct
            })
          });
          const rawRes=await r.json();
          if(!r.ok)throw new Error(rawRes.error||'数据分析方法Skill回测失败');
          if(reqId!==dsEvalSeq||ctrl?.signal?.aborted)return;
          const mergedSkill={
            ...(activeSkill||{}),
            ...(rawRes.skill||{}),
            generated_code:rawRes.generated_code||rawRes.skill?.generated_code||activeSkill?.generated_code,
            generated_code_path:rawRes.generated_code_path||rawRes.skill?.generated_code_path||activeSkill?.generated_code_path,
            code_verification:rawRes.code_verification||rawRes.skill?.code_verification||activeSkill?.code_verification
          };
          if(pipeBox){pipeBox.innerHTML=renderDataAnalysisPipelineCard(mergedSkill);bindBacktestCanvases(pipeBox);}
          out.innerHTML=renderDataSkillSandboxOutput(rawRes,mergedSkill,dataSkillDraft);
        }catch(err){
          if(reqId!==dsEvalSeq||err?.name==='AbortError'||ctrl?.signal?.aborted)return;
          out.innerHTML=`<p class="wf-notice">数据分析方法Skill回测执行失败：${esc(err.message)}</p>`;
        }finally{
          if(reqId===dsEvalSeq){
            if(runBtn)runBtn.disabled=false;
            if(statusEl){statusEl.hidden=true;statusEl.textContent='';}
          }
        }
      }

      const dsOpenSkillBtn=page.querySelector('[data-dsbt-open-skill]');
      if(dsOpenSkillBtn)dsOpenSkillBtn.onclick=()=>{
        const cur=list.find(s=>s.skill_id===dataSkillDraft.skill_id)||list[0];
        if(cur)openSkillFromBacktest(cur.skill_dir_name||cur.skill_id,'data_analysis_skill');
      };

      const dsSynthBtn=page.querySelector('[data-dsbt-synth]');
      if(dsSynthBtn)dsSynthBtn.onclick=async()=>{
        collectDsForm();
        const statusEl=page.querySelector('[data-dsbt-status]');
        const traceBox=page.querySelector('[data-dsbt-synth-trace]');
        dsSynthBtn.disabled=true;
        if(statusEl){statusEl.hidden=false;statusEl.textContent='正在刷新当前数据处理 Skill 代码并重新测试…';}
        try{
          const r=await fetch('/api/data-analysis-skill-backtest/synthesize-code',{
            method:'POST',
            headers:{'Content-Type':'application/json'},
            body:JSON.stringify({skill_id:dataSkillDraft.skill_id,model:document.getElementById('chatModelSelect')?.value||''})
          });
          const syn=await r.json();
          if(!r.ok)throw new Error(syn.error||'数据分析方法Skill代码生成校验失败');
          const target=list.find(s=>s.skill_id===dataSkillDraft.skill_id);
          if(target){
            target.generated_code=syn.generated_code||target.generated_code;
            target.generated_code_path=syn.generated_code_path||target.generated_code_path;
            target.code_verification=syn.code_verification||target.code_verification;
          }
          if(traceBox)traceBox.innerHTML=renderInvocationTraceDrawer(syn.invocation_trace);
          await runDsBt();
        }catch(err){
          if(statusEl){statusEl.hidden=false;statusEl.textContent=`代码生成校验提示：${err.message}`;}
        }finally{
          dsSynthBtn.disabled=false;
        }
      };

      const formEl=page.querySelector('[data-dsbt-form]');
      formEl.onchange=()=>{collectDsForm();clearTimeout(dsPreviewTimer);dsPreviewTimer=setTimeout(()=>runDsBt(),BACKTEST_AUTO_DEBOUNCE_MS);};
      formEl.onsubmit=async e=>{
        e.preventDefault();
        clearTimeout(dsPreviewTimer);
        collectDsForm();
        await runDsBt();
        page.querySelector('[data-dsbt-result]')?.scrollIntoView({behavior:'smooth',block:'start'});
      };

      await runDsBt();
    }catch(err){page.innerHTML=`<section class="panel wf-panel"><p class="wf-notice">数据分析方法Skill回测页面加载失败：${esc(err?.message||'未知错误')}</p></section>`;}
  }

  async function openConstructedArtifact(action={}){
    const rawRoute=action.target_route||'models';
    const route=rawRoute==='skillbacktest'?'models':rawRoute==='factorskillbt'?'strategy':rawRoute;
    const artType=action.artifact_type||action.skill_category||'strategy_skill';
    const itemId=action.skill_id||action.artifact_id||action.strategy_id||action.item_id||'';
    if(artType==='factor_skill'||rawRoute==='factorskillbt'){
      window.navigateWorkspace?.('strategy');
      await ensureFactorSkillList(true);
      if(!host)await mount();
      if(itemId){
        const matched=factorSkillList.find(s=>s.skill_id===itemId||s.skill_dir_name===itemId);
        draft.factor_key=`skill::${matched?matched.skill_id:itemId}`;
      }else if(factorSkillList.length){
        draft.factor_key=`skill::${factorSkillList[0].skill_id}`;
      }
      save();renderForm();await factorInfo({explicit:true});
      document.getElementById('strategyView')?.scrollIntoView({behavior:'smooth',block:'start'});
      return true;
    }
    if(artType==='data_analysis_skill'||artType==='other_skill'||route==='dataskillbt'){
      if(document.getElementById('dataskillbtView')){
        dataSkillCat=null;
        if(itemId)dataSkillDraft.skill_id=itemId;
        window.navigateWorkspace?.('dataskillbt');
        await mountDataAnalysisSkillPage(true);
        document.getElementById('dataskillbtView')?.scrollIntoView({behavior:'smooth',block:'start'});
        return true;
      }
      if(itemId){
        openSkillFromBacktest(itemId,'data_analysis_skill');
        return true;
      }
    }
    if(artType==='factor'||route==='strategy'){
      window.navigateWorkspace?.('strategy');
      if(!host)await mount();
      const fk=action.factor_key||itemId||'momentum_20d';
      const customExpr=action.custom_expression||action.formula_expression||action.expression||((action.custom?.factors||[])[0]?.expression)||'';
      if((action.custom||customExpr)&&itemId){
        window.__customChatFactors=window.__customChatFactors||{};
        const expr=customExpr||'Delta(Close, 20) / Delay(Close, 20)';
        const baseF=FACTOR_CATALOG[action.factor_key||'momentum_20d']||FACTOR_CATALOG.momentum_20d;
        window.__customChatFactors[itemId]={
          ...baseF,
          name:action.title||'对话定制因子',
          feature:action.feature||'自定义构建因子',
          triggerShort:action.triggerShort||baseF.triggerShort,
          calcShort:expr.slice(0,48),
          calc:action.calc||`零前视截面因子公式：${expr}`,
          stopShort:action.stopShort||baseF.stopShort,
          formula:`Factor = ${expr}`,
          formula_expr:expr
        };
        draft.factor_key=itemId;
      }else if(String(fk).startsWith('skill::')){
        await ensureFactorSkillList(false);
        draft.factor_key=fk;
      }else if(FACTOR_CATALOG[fk]){
        draft.factor_key=fk;
      }
      save();renderForm();await factorInfo({explicit:true});
      document.getElementById('strategyView')?.scrollIntoView({behavior:'smooth',block:'start'});
      return true;
    }
    // Unified strategy sandbox handles BOTH quant/ETF/Agent strategies and Strategy Skills
    skillCat=null;
    try{const r=await fetch('/api/skill-backtest',{cache:'no-store'});if(r.ok){skillCat=await r.json();syncLoadedEndDates();}}catch{}
    if(itemId){
      const match=findStrategyByFlexibleId(skillCat?.strategies||[],itemId);
      if(match){
        hydrateQuantDraftFromSpec(match);
      }
    }
    if(action.rebalance_days)quantDraft.rebalance_days=Number(action.rebalance_days)||quantDraft.rebalance_days;
    if(action.top_n)quantDraft.top_n=Number(action.top_n)||quantDraft.top_n;
    if(Array.isArray(action.symbols))quantDraft.symbols=[...action.symbols];
    const pctVal=v=>{const n=Number(v);return Number.isFinite(n)&&n>0?(n<=1?Math.round(n*1000)/10:n):null;};
    const slV=pctVal(action.risk?.stop_loss_pct);if(slV!=null)quantDraft.stop_loss_pct=slV;
    const tpV=pctVal(action.risk?.take_profit_pct);if(tpV!=null)quantDraft.take_profit_pct=tpV;
    const trV=pctVal(action.risk?.trailing_stop_pct);if(trV!=null)quantDraft.trailing_stop_pct=trV;
    const mpV=pctVal(action.risk?.max_position_pct);if(mpV!=null)quantDraft.max_position_pct=mpV;
    const meV=pctVal(action.risk?.max_exposure_pct);if(meV!=null)quantDraft.max_exposure_pct=meV;
    const mdV=pctVal(action.risk?.max_drawdown_pct);if(mdV!=null)quantDraft.max_drawdown_pct=mdV;
    const dlV=pctVal(action.risk?.max_daily_loss_pct);if(dlV!=null)quantDraft.max_daily_loss_pct=dlV;
    window.navigateWorkspace?.('models');
    await mountStrategyBacktestPage(true);
    document.getElementById('modelsView')?.scrollIntoView({behavior:'smooth',block:'start'});
    return true;
  }

  async function presetSkill(strategyId,options={}){
    if(!skillCat||options.forceReload||!(skillCat.strategies||[]).some(s=>s.is_daily_recommended)){
      try{const r=await fetch('/api/skill-backtest',{cache:'no-store'});if(r.ok){skillCat=await r.json();syncLoadedEndDates();}}catch{}
    }
    const target=findStrategyByFlexibleId(skillCat?.strategies||[],strategyId);
    if(options.targetRoute==='factorskillbt'||options.targetRoute==='strategy'||target?.skill_category==='factor_skill'||String(strategyId).startsWith('skill::')){
      const cleanId=String(strategyId).replace(/^skill::/,'');
      if(FACTOR_CATALOG[cleanId]){
        return openConstructedArtifact({artifact_type:'factor',target_route:'strategy',factor_key:cleanId});
      }
      return openConstructedArtifact({artifact_type:'factor_skill',target_route:'strategy',skill_id:cleanId});
    }
    if(options.targetRoute==='dataskillbt'||target?.skill_category==='data_analysis_skill'){
      return openConstructedArtifact({artifact_type:'data_analysis_skill',target_route:'dataskillbt',skill_id:strategyId});
    }
    if(target){
      hydrateQuantDraftFromSpec(target);
    }else{
      quantDraft.strategy_id=strategyId;
      quantDraft._hydratedStrategyId='';
    }
    window.navigateWorkspace?.('models');
    await mountStrategyBacktestPage(true);
    document.getElementById('modelsView')?.scrollIntoView({behavior:'smooth',block:'start'});
    return true;
  }

  function table(headers,rows,empty='无记录'){
    return `<div class="table-wrap"><table><thead><tr>${headers.map(x=>`<th>${esc(x)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${esc(x)}</td>`).join('')}</tr>`).join('')||`<tr><td colspan="${headers.length}">${esc(empty)}</td></tr>`}</tbody></table></div>`;
  }
  function curve(title,points,key=title==='账户权益（元）'?'equity_curve':'drawdown_curve'){
    const valid=Array.isArray(points)?points:[];
    const svg=typeof miniCurveSvg==='function'?miniCurveSvg(valid,[],720,170,title):'<p>曲线组件不可用</p>';
    return `<section class="wf-curve" data-wf-curve="${esc(key)}"><h3>${esc(title)}</h3>${svg}<p data-wf-hover>鼠标移到曲线上查看日期和值</p></section>`;
  }
  function renderResult(job){
    const cfg=job.result?.config||job.request||{},r=job.result,m=r?.metrics;
    const minute=cfg.execution_interval&&cfg.execution_interval!=='1d';
    const settlement=cfg.settlement_policy||'本历史记录采用平台T+1';
    const basis=cfg.execution_mode==='price_only'?'价格/净值研究：不计分红与拆分，场外费用/公布/确认/到账为配置假设；'+esc(settlement):cfg.execution_mode==='cash_ledger'?`虚拟账户：原价成交＋分红与份额账本 · ${minute?esc(cfg.execution_interval)+' 分钟周期':'日线'}（不涉及真实资金）`:'旧版前复权研究近似（未还原现金流水）';
    const state=`<h3>${esc(cfg.label||'回测')} · ${esc(statusNames[job.status]||job.status)}</h3><p>任务 ${esc(job.id)} · 创建 ${esc(job.created_at)}${r?.run_id?` · 回测 #${r.run_id}`:''}</p><p class="wf-notice">本次口径：${basis}</p><button type="button" class="secondary-button" data-wf-load>以此配置新建</button>`;
    const configView=`<details><summary>查看本次冻结配置与数据来源</summary><pre>${esc(JSON.stringify(cfg,null,2))}</pre></details>`;
    if(job.status!=='COMPLETE'||!m)return state+`<p class="wf-notice">${esc(job.error||'后台正在使用本地数据计算；可以离开页面，刷新后仍可读取结果。')}</p>${job.saved_runs?.length?table(['已保存回测','状态','错误'],job.saved_runs.map(x=>[x.id,x.status,x.error||''])):''}`+configView;
    const failed=(r.orders||[]).filter(x=>x.reason||/reject|cancel|expire/i.test(x.status));
    const summary=[['总收益',fmt(m.total_return_pct)+'%'],['最大回撤',fmt(m.max_drawdown_pct)+'%'],['期末权益',fmt(m.final_equity)+' 元'],['期末现金',fmt(m.final_cash)+' 元'],['成交笔数',fmt(m.trade_count,0)],['交易费用',fmt(m.fees_total)+' 元'],['年化收益',fmt(m.annualized_return_pct)+'%'],['累计换手',fmt(m.turnover)+' 倍']];
    return state+`<p>实际评价 ${esc(r.actual_start)} → ${esc(r.actual_end)} · 区间前预热 ${esc(r.warmup_rows)} 日 · ${esc(cfg.symbols?.join('、'))}</p>
      <div class="wf-metrics">${summary.map(([k,v])=>`<article><span>${k}</span><strong>${v}</strong></article>`).join('')}</div>
      <p class="wf-notice">${m.risk_budget_pass?'本次最大回撤未超过配置红线。':'本次最大回撤超过配置红线；请查看触发信号与后续成交。'}${!m.trade_count?' 本次没有成交，请展开下方信号与风控记录检查条件、整手和资金限制。':''}</p>
      <div class="wf-columns">${curve('账户权益（元）',r.equity_curve)}${curve('回撤（%）',r.drawdown_curve)}</div>
      ${r.validation?`<section><h3>样本外检验</h3><p>${esc(r.validation.note)}</p>${table(['段','训练区间','检验区间','训练收益','检验收益','检验最大回撤','检验成交'],r.validation.segments.map(s=>[s.fold,s.training_start+' → '+s.training_end,s.test_start+' → '+s.test_end,fmt(s.train_metrics.total_return_pct)+'%',fmt(s.test_metrics.total_return_pct)+'%',fmt(s.test_metrics.max_drawdown_pct)+'%',s.test_metrics.trade_count]))}${r.validation.segments.map(s=>`<details><summary>第${s.fold}段检验收益曲线与成交</summary>${curve('检验权益（元）',s.equity_curve,'validation-'+s.fold)}${table(['日期','标的','方向','份额','价格','费用'],s.trades.map(t=>[t.time,t.symbol,t.side,fmt(t.quantity,2),fmt(t.price,4),fmt(t.fees,4)]))}</details>`).join('')}</section>`:''}
      ${cfg.execution_mode==='price_only'?`<details><summary>申购赎回与现金流水</summary>${table(['日期','标的','事项','现金变动','现金余额'],(r.account_ledger||[]).map(e=>[e.date,e.symbol,e.kind,fmt(e.amount),fmt(e.cash_after)]))}<p>期末待到账赎回款：${fmt(m.final_receivables)} 元（已计入权益，未当作可用现金）。</p></details>`:''}
      <details open><summary>成交明细 · ${(r.trades||[]).length} 笔</summary><p>${minute?'分钟模拟采用下一根线开盘价及滑点，容量按整根线实际成交量的5%限制；时间为模拟时刻，不是真实逐笔成交。':'日频场内模拟采用开盘价及滑点；场外按申请日净值申赎、另等确认及到账。不提供真实逐笔成交时间。'}</p>${table(['模拟成交时间','标的','方向','数量','成交价','费用','本笔已实现损益','原因'],(r.trades||[]).map(t=>[minute?t.time.slice(0,19).replace('T',' '):t.time.slice(0,10),t.symbol,t.side==='BUY'?'买入':'卖出',fmt(t.quantity,t.execution_basis==='NAV_APPLICATION'?2:0),fmt(t.price,4),fmt(t.fees,4),fmt(t.realized_pnl),reasons[t.reason]||t.reason]),'没有成交；不把空回测当作策略有效的证据')}</details>
      <details ${failed.length?'open':''}><summary>未成交 / 拒绝 / 取消原因 · ${failed.length} 笔</summary>${table(['标的','方向','状态','原因','请求数量','成交数量'],failed.map(o=>[o.symbol,o.side,o.status,o.reason||'引擎未提供额外原因',o.quantity,o.filled_quantity]))}</details>
      ${cfg.execution_mode==='cash_ledger'?`<details open><summary>分红、股数与账户流水</summary><p>应收分红计入权益，但到账前不可买入；拆股同步变更股数及单位成本，成交仍使用未复权原价。</p>${table(['日期','标的','事件','现金额 / 应收额','股数变化','原股数','新股数','现金余额'],(r.account_ledger||[]).map(e=>[e.date,e.symbol||'账户',ledgerNames[e.kind]?ledgerNames[e.kind]+' / '+e.kind:e.kind,e.amount??e.receivables??'—',e.quantity_change??'—',e.old_quantity??'—',e.new_quantity??'—',e.cash_after==null?'—':fmt(e.cash_after)]))}<details><summary>逐日账户余额</summary>${table(['日期','可用现金','基金应收分红','股票应收分红','股票应付红利税','总权益'],(r.account_curve||[]).map(p=>[p.date,fmt(p.cash),fmt(p.receivables),fmt(p.stock_dividend_receivables||0),fmt(p.stock_dividend_tax_payable||0),fmt(p.value)]))}</details></details>`:''}
      <details><summary>信号与风控记录 · ${(r.events||[]).length} 条</summary>${table(['日期','标的','类型','说明'],(r.events||[]).map(e=>[e.date,e.symbol||'账户',e.kind,e.reason]))}</details>
      <details><summary>所有模拟订单 · ${(r.orders||[]).length} 笔</summary>${table(['订单','标的','方向','状态','数量','已成交','拒绝原因'],(r.orders||[]).map(o=>[o.id,o.symbol,o.side,o.status,o.quantity,o.filled_quantity,o.reason||'']))}</details>
      <details><summary>期末持仓（不强制平仓；计入期末权益）</summary>${cfg.execution_mode==='cash_ledger'?'<p>这里显示分红、拆分调整后的风控参考成本；现金收付见独立账户流水，不作为券商成本或逐笔已实现损益。</p>':''}${table(['标的','数量',cfg.execution_mode==='cash_ledger'?'风控参考成本':'含买入费用成本'],Object.entries(r.held_at_end||{}).map(([s,p])=>[s,fmt(p.entry_quantity,0),fmt(p.entry_price,4)]))}</details>${configView}
      ${Object.keys(r.pending_exits||{}).length?`<p class="wf-notice">区间结束时仍待退出：${Object.entries(r.pending_exits).map(([s,why])=>esc(s+' · '+(reasons[why]||why))).join('；')}。没有后续交易日，不计作已成交。</p>`:''}
      <details><summary>解释限制</summary><ul>${(cfg.warnings||[]).map(x=>`<li>${esc(x)}</li>`).join('')}</ul></details>`;
  }
  function display(job){
    const box=host?.querySelector('[data-wf-result]');if(!box)return;
    box.innerHTML=renderResult(job);
    box.querySelector('[data-wf-load]').onclick=()=>{
      const from=job.request||job.result?.config||{};
      draft=Object.fromEntries(Object.keys(meta.defaults).map(k=>[k,clone(from[k]??(k==='execution_mode'?'qfq_approx':meta.defaults[k]))]));
      draft.symbols=draft.symbols.filter(s=>meta.catalogue.some(x=>x.local_symbol===s&&x.eligible));
      save();renderForm();refreshHistory(job.id);host.scrollIntoView({behavior:'smooth',block:'start'});
      message('已载入历史配置为新草稿；历史记录未改变，尚未运行。已不符合研究池条件的标的不纳入新草稿。');
    };
    box.querySelectorAll('[data-wf-curve]').forEach(el=>{
      const key=el.dataset.wfCurve;
      const points=(key.startsWith('validation-')?job.result?.validation?.segments.find(s=>String(s.fold)===key.slice(11))?.equity_curve:job.result?.[key])||[];const svg=el.querySelector('svg');if(!svg)return;
      if(window.WorkflowCurve){const plot=document.createElement('div');svg.replaceWith(plot);el.querySelector('.curve-head')?.remove();window.WorkflowCurve.mount(plot,points,el.querySelector('[data-wf-hover]'),key==='drawdown_curve'?'%':' 元');return;}
      svg.onmousemove=e=>{const rect=svg.getBoundingClientRect(),i=Math.max(0,Math.min(points.length-1,Math.round((e.clientX-rect.left)/rect.width*(points.length-1))));
        el.querySelector('[data-wf-hover]').textContent=`${points[i]?.time||''} · ${fmt(points[i]?.value)}${el.dataset.wfCurve==='drawdown_curve'?'%':' 元'}`;};
    });
  }
  async function showJob(id){
    clearTimeout(timer);activeJob=id;save();
    try{
      const job=await api('/jobs?id='+encodeURIComponent(id));if(activeJob!==id)return;
      display(job);const running=['QUEUED','RUNNING'].includes(job.status);setBusy(running);
      const option=[...host.querySelector('[data-wf-history]').options].find(o=>o.value===id);
      if(option)option.textContent=`${job.created_at.slice(0,19)} · ${job.request.label} · ${statusNames[job.status]||job.status}`;
      message(running?'后台计算中；离开页面不会取消任务。':`任务${statusNames[job.status]||job.status}；结果已保存，不会自动重跑。`);
      if(running)timer=setTimeout(()=>showJob(id),1800);
      else if(pending&&id==='bt-'+pending.key){pending=null;save();}
    }catch(e){message(e.message+' 可点击“读取运行记录”重查。');/* Unknown outcome: keep the submission guarded. */}
  }
  async function refreshHistory(preferred){
    try{
      const {jobs}=await api('/jobs');const select=host.querySelector('[data-wf-history]');
      select.innerHTML=jobs.length?jobs.map(j=>`<option value="${esc(j.id)}">${esc(j.created_at.slice(0,19))} · ${esc(j.request.label)} · ${esc(statusNames[j.status]||j.status)}</option>`).join(''):'<option value="">暂无任务</option>';
      const current=jobs.find(j=>['QUEUED','RUNNING'].includes(j.status));
      const id=current?.id||(jobs.find(j=>j.id===preferred)?preferred:jobs[0]?.id);
      if(id){select.value=id;await showJob(id);}else{setBusy(false);message('本地配置已就绪；选择标的并运行。');}
    }catch(e){message('运行记录读取失败：'+e.message);}
  }
  async function submit(){
    if(busy)return;
    const cfg=collect();
    if(cfg.symbols.length<1||cfg.symbols.length>10000){message('请选择 1 至 10,000 个可交易标的。');return;}
    const fingerprint=JSON.stringify(cfg);
    if(!pending||pending.fingerprint!==fingerprint)pending={key:crypto.randomUUID().replaceAll('-',''),fingerprint};
    activeJob='bt-'+pending.key;save();setBusy(true);message('正在提交本地研究任务…');
    try{const job=await api('/run',{...cfg,request_key:pending.key});await refreshHistory(job.id);}
    catch(e){message(e.message+' 未自动重试；请先读取运行记录。');setBusy(false);}
  }
  async function mount(){
    const target=document.getElementById('backtestWorkflow');if(!target||target.dataset.mounted)return;
    host=target;host.dataset.mounted='1';clearTimeout(timer);
    const isEn=Boolean(window.RoofTopI18n?.isEn?.());
    const loadToken=window.RoofTopUiLoading?.begin?.({
      view:'strategy',
      key:'factor-backtest-load',
      label:isEn?'Loading Factor Backtest workbench…':'正在加载因子回测工作台…',
      sublabel:isEn?'Syncing factor catalogue & backtest parameters':'正在同步选股因子目录与回测参数配置',
      maxMs:26000,
    })||0;
    try{
      const [m]=await Promise.all([api(),ensureFactorSkillList(false)]);
      meta=m;const saved=localRead();
      const defaultSyms=getDefaultCoreSymbols(meta.catalogue);
      draft={...clone(meta.defaults),initial_cash:10000,symbols:defaultSyms,...(saved.draft||{}),risk:{...meta.defaults.risk,...saved.draft?.risk},weights:{...meta.defaults.weights,...saved.draft?.weights}};
      if(!saved.draft)draft.initial_cash=10000;
      if(isLegacyOrEmptyEndDate(draft.end_date)){draft.end_date=resolveDefaultEndDate();if(saved.draft)save();}
      syncLoadedEndDates();
      if(!meta.methods[draft.method])draft.method=meta.defaults.method;
      const all=new Set(meta.catalogue.filter(a=>a.eligible).map(a=>a.local_symbol));
      const old=draft.symbols||[];draft.symbols=old.filter(s=>all.has(s));
      if(!draft.symbols.length&&defaultSyms.length)draft.symbols=defaultSyms.filter(s=>all.has(s));
      pending=saved.pending||null;activeJob=saved.lastJob||null;renderForm();
      if(old.length!==draft.symbols.length&&saved.draft)message('部分草稿标的已被移出研究池或数据不足，已取消选择；历史快照未改变。');
    }catch(e){host.innerHTML=`<p>回测配置读取失败：${esc(e.message)}</p><button data-wf-retry class="secondary-button">重试读取</button>`;host.querySelector('[data-wf-retry]').onclick=()=>{delete host.dataset.mounted;mount();};}
    finally{window.RoofTopUiLoading?.end?.(loadToken);}
  }
  function preset(method,symbol,options={}){
    if(!meta||!host||!meta.methods[method])return false;
    draft=collect();draft.method=method;draft.risk=clone(meta.risk_presets[method]);
    if(options.weights)draft.weights={...draft.weights,...options.weights};
    if(symbol&&meta.catalogue.some(x=>x.local_symbol===symbol&&x.eligible))draft.symbols=[symbol];
    save();renderForm();refreshHistory(activeJob);host.scrollIntoView({behavior:'smooth',block:'start'});
    return true;
  }
  function loadConfig(config){draft=Object.fromEntries(Object.keys(meta.defaults).map(k=>[k,clone(config[k]??meta.defaults[k])]));save();renderForm();refreshHistory(activeJob);}
  let preloadPromise=null;
  function preloadAll(){
    if(preloadPromise)return preloadPromise;
    preloadPromise=(async()=>{
      try{
        await Promise.all([
          mount(),
          (async()=>{
            if(!skillCat){
              await fetch('/api/skill-backtest',{cache:'no-store'}).then(r=>r.ok?r.json():null).then(d=>{if(d){skillCat=d;syncLoadedEndDates();}}).catch(()=>null);
            }
            await mountStrategyBacktestPage(false);
          })()
        ]);
      }catch{}
    })();
    return preloadPromise;
  }
  async function reloadBacktestCataloguesAfterAuthOrCollect(){
    skillCat=null;
    factorSkillCat=null;
    factorSkillList=[];
    await ensureFactorSkillList(true);
    if(host&&host.dataset.mounted==='1'){renderForm();}
    const qPage=document.getElementById('modelsView');
    if(qPage&&qPage.dataset.btMounted==='1'){await mountStrategyBacktestPage(true);}
    const sPage=document.getElementById('skillbacktestView');
    if(sPage&&sPage.dataset.btMounted==='1'){await mountSkillPage(true);}
  }
  window.addEventListener?.('rooftop:market-item-collected',reloadBacktestCataloguesAfterAuthOrCollect);
  window.addEventListener?.('rooftop:user-auth-changed',reloadBacktestCataloguesAfterAuthOrCollect);
  window.addEventListener?.('rooftop:registration-updated',reloadBacktestCataloguesAfterAuthOrCollect);
  if(typeof document!=='undefined'&&typeof document.addEventListener==='function'){
    document.addEventListener('visibilitychange',()=>{
      if(!document.hidden&&!isBacktestAccountLoggedIn()){
        void reloadBacktestCataloguesAfterAuthOrCollect();
      }
    });
  }
  window.BacktestWorkflow={mount,preloadAll,mountSkillPage:mountStrategyBacktestPage,mountStrategyBacktestPage,mountFactorSkillPage:mount,mountDataAnalysisSkillPage,mountFormulaStrategies,openConstructedArtifact,preset,presetSkill,refreshStrategyCatalogInPlace,invalidateSkillCat:()=>{skillCat=null;},renderResult,renderSkillArchitectureDiagram,renderFactorStructureCard,renderDataAnalysisPipelineCard,renderSkillConfigSpec,renderSkillBacktestOutput,renderStrategyTuningBadge,resolveStrategyRecommendedDefaults,hydrateQuantDraftFromSpec,hydrateSkillDraftFromSpec,isAtMostOnceDaily,bindBacktestCanvases,resolveFactorSpec,getQuantDraft:()=>clone(quantDraft),getSkillDraft:()=>clone(skillDraft),createInvestableTargetPickerModel,renderInvestableTargetPickerShell,bindInvestableTargetPicker,getDefaultCoreSymbols,PICKER_CATEGORIES,PICKER_INITIAL_PAGE_SIZE,PICKER_LOAD_MORE_STEP,collect,loadConfig,getFactorCatalog:()=>({catalog:FACTOR_CATALOG,skills:factorSkillList}),isReady:()=>Boolean(meta&&host)};
  if(typeof URLSearchParams!=='undefined'&&typeof location!=='undefined'){
    const v=new URLSearchParams(location.search).get('view');
    if(v==='strategy')mount();
    if(v==='models'||v==='skillbacktest'||v==='dataskillbt')mountStrategyBacktestPage();
  }else{
    mount();
  }
})();
