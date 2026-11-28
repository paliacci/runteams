/* Shared product chrome. Business state and navigation stay in index.html. */
(function (global) {
  'use strict';
  const escape = value => String(value ?? '').replace(/[&<>"']/g, char =>
    ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));

  function navigationItem({label, labelKey, icon, action, selected = false, className = '', disabled = false, disclosure}) {
    const expanded = disclosure ? ` aria-expanded="${disclosure.expanded}"` : '';
    const controls = disclosure?.controls ? ` aria-controls="${escape(disclosure.controls)}"` : '';
    const chevron = disclosure ? '<span class="rail-section-chevron" aria-hidden="true"><svg class="i"><use href="#i-chev"></use></svg></span>' : '';
    return `<button class="rail-primary-action ${escape(className)} ${selected ? 'on' : ''}" type="button" aria-current="${selected ? 'page' : 'false'}"${expanded}${controls} ${disabled?'disabled':`onclick="${escape(action)}"`}>${icon}<span${labelKey?` data-app-i18n="${escape(labelKey)}"`:""}>${escape(label)}</span>${chevron}</button>`;
  }

  function modeTabs(mode, icon, select = 'setRailNavTab') {
    return `<div class="rail-mode-switch" role="tablist" aria-label="侧栏内容" data-app-i18n-aria-label="shell.sidebarContent" onkeydown="RunTeamsShell.moveMode(event)">${[['team','工作区','flow'], ['bots','员工','users']].map(([key,label,glyph]) => `<button type="button" role="tab" data-rail-tab="${key}" aria-selected="${mode === key}" tabindex="${mode === key ? 0 : -1}" class="${mode === key ? 'on' : ''}" onclick="${select}('${key}')">${icon(glyph)}<span data-app-i18n="shell.mode.${key}">${label}</span></button>`).join('')}</div>`;
  }

  function nextTab(event) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
        !['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
    const buttons = [...event.currentTarget.querySelectorAll('[role="tab"]:not(:disabled)')];
    const index = buttons.indexOf(event.target);
    if (index < 0) return;
    event.preventDefault();
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 :
      (index + (event.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length;
    return buttons[next];
  }

  function moveMode(event) {
    const next = nextTab(event);
    if (!next) return;
    const key = next.dataset.railTab;
    next.click();
    requestAnimationFrame(() => document.querySelector(`.rail-mode-switch [data-rail-tab="${key}"]`)?.focus());
  }

  function moveWindowTab(event) {
    const next = nextTab(event);
    if (!next) return;
    next.focus();
    next.click();
  }

  // Only tab-local display counters are retained. Routes and business records
  // continue through the existing router and its normal authorization checks.
  const historyKey = 'runteamsNavigation';
  const historyStorageKey = 'runteams_navigation_history_v1';
  let navigation = null;
  let historyMoving = false;
  let historyGuard = null;
  let interruptedTraversal = null;

  function setHistoryGuard(guard) {
    historyGuard = guard;
  }

  function navigationState() {
    if (navigation) return navigation;
    if (!global.history || !global.location) return {index:0, end:0};
    const saved = global.history.state?.[historyKey];
    const valid = saved && typeof saved.id === 'string' && Number.isSafeInteger(saved.index) && saved.index >= 0;
    navigation = valid ? {id:saved.id,index:saved.index,end:saved.end} : {id:global.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`,index:0,end:0};
    try {
      const range = JSON.parse(global.sessionStorage.getItem(historyStorageKey) || 'null');
      if (range?.id === navigation.id && Number.isSafeInteger(range.end) && range.end >= navigation.index) navigation.end = range.end;
    } catch (_) {}
    if (!Number.isSafeInteger(navigation.end) || navigation.end < navigation.index) navigation.end = navigation.index;
    saveNavigationState();
    return navigation;
  }

  function saveNavigationState() {
    try {
      global.history.replaceState({...global.history.state,[historyKey]:{...navigation}}, '', global.location.href);
      global.sessionStorage.setItem(historyStorageKey, JSON.stringify({id:navigation.id,end:navigation.end}));
    } catch (_) {}
  }

  function syncHistoryControls() {
    const state = navigationState();
    document.querySelectorAll?.('[data-history-direction]').forEach(button => {
      button.disabled = historyMoving || button.dataset.historyPending === 'true' || (button.dataset.historyDirection === 'back' ? state.index <= 0 : state.index >= state.end);
    });
  }

  function recordNavigation(replace) {
    const state = navigationState();
    if (!replace) { state.index++; state.end = state.index; }
    historyMoving = false;
    saveNavigationState();
    syncHistoryControls();
  }

  function goHistory(direction) {
    const state = navigationState();
    if (historyMoving || ![-1,1].includes(direction) || (direction < 0 ? state.index <= 0 : state.index >= state.end)) return;
    historyMoving = true;
    syncHistoryControls();
    global.history.go(direction);
  }

  function historyShortcut(event) {
    if (!global.chrome?.webview || !event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
        event.defaultPrevented || event.isComposing || !['ArrowLeft','ArrowRight'].includes(event.key)) return;
    if (document.getElementById('modalHost') || document.body.inert) return;
    const direction = event.key === 'ArrowLeft' ? 'back' : 'forward';
    const button = [...document.querySelectorAll(`[data-history-direction="${direction}"]:not(:disabled)`)].find(el => el.getClientRects().length);
    if (!button) return;
    event.preventDefault();
    if (!event.repeat) button.click();
  }

  function handleHistoryChange(event) {
    const next = global.history.state?.[historyKey];
    const sameStack = next?.id === navigation.id && Number.isSafeInteger(next.index) && next.index >= 0;
    if (sameStack && (interruptedTraversal || (next.index !== navigation.index && historyGuard?.needsSave()))) {
      // A popstate arrives after the history cursor moves. Keep the editor mounted
      // and restore its original entry before offering to save or discard.
      event.stopImmediatePropagation();
      const move = interruptedTraversal || {id:next.id, source:navigation.index, target:next.index};
      if (next.index !== move.source) {
        interruptedTraversal = move;
        historyMoving = true;
        syncHistoryControls();
        global.history.go(move.source - next.index);
        return;
      }
      interruptedTraversal = null;
      historyMoving = false;
      syncHistoryControls();
      const available = () => navigation.id === move.id && navigation.index === move.source;
      const resume = () => { if (available()) global.history.go(move.target - move.source); };
      if (historyGuard.needsSave()) historyGuard.confirm(resume, available);
      else resume();
      return;
    }
    interruptedTraversal = null;
    if (sameStack) navigation.index = next.index;
    else { navigation = null; navigationState(); }
    historyMoving = false;
    saveNavigationState();
    syncHistoryControls();
  }

  function historyActions(icon, pending = false) {
    // Keep the rail's render signature stable as history availability changes.
    // Updating button properties must not remount a scrolled employee list.
    return [['back','后退',-1,'rail-back'],['forward','前进',1,'rail-forward']].map(([key,label,direction,glyph]) => `<button class="rail-window-action rail-history-${key}" type="button" title="${label}" aria-label="${label}" data-app-i18n-aria-label="shell.history.${key}" data-app-i18n-title="shell.history.${key}" data-history-direction="${key}" data-history-pending="${pending}" disabled onclick="RunTeamsShell.goHistory(${direction})">${icon(glyph)}</button>`).join('');
  }

  function windowActions(content, pending = false) {
    return `<div class="rail-window-actions shell-navigation${pending ? ' boot-window-actions' : ''}">${content}</div>`;
  }

  function settingsToolbar(icon) {
    return windowActions(`<button class="rail-window-action rail-history-back" type="button" title="返回" aria-label="返回" data-app-i18n-aria-label="shell.settingsBack" data-app-i18n-title="shell.settingsBack" onclick="accountSettingsClose()">${icon('rail-back')}</button>`);
  }

  const appleKeyboard = /Mac|iPhone|iPad/.test(global.navigator?.platform || '');
  function commandShortcut(key) {
    return {label: (appleKeyboard ? '⌘' : 'Ctrl+') + key, aria: (appleKeyboard ? 'Meta+' : 'Control+') + key};
  }

  function topActions(icon, extra = '', options = {}) {
    const pending = options.pending === true;
    const shortcut = commandShortcut('K');
    return windowActions(`${historyActions(icon,pending)}<button class="rail-window-action rail-top-search" type="button" title="搜索（${shortcut.label}）" aria-label="搜索对话、智能体团队和文档" data-app-i18n-aria-label="shell.searchLabel" data-app-i18n-title="${appleKeyboard ? 'shell.searchTitle' : 'shell.searchTitleCtrl'}" aria-keyshortcuts="${shortcut.aria}" ${pending ? 'disabled' : ''} onclick="openRailSearch(this)">${icon('search-rail')}</button>${extra}<button class="rail-window-action rail-collapse" type="button" title="折叠侧边栏" aria-label="折叠侧边栏" data-app-i18n-aria-label="shell.collapse" data-app-i18n-title="shell.collapse" ${pending ? 'disabled' : ''} onclick="collapseRail()">${icon('rail-panel-close')}</button>`,pending);
  }

  function collapsedActions(icon) {
    return `<div class="rail-collapsed-tools shell-navigation">${historyActions(icon)}<button class="rail-window-action rail-reopen" type="button" title="展开侧边栏" aria-label="展开侧边栏" data-app-i18n-aria-label="shell.expand" data-app-i18n-title="shell.expand" onclick="expandRail()">${icon('rail-panel-open')}</button></div>`;
  }

  function trashEntry({surface, icon}) {
    return `<nav class="rail-trash-navigation" aria-label="垃圾箱" data-app-i18n-aria-label="trash.title">${navigationItem({label:'垃圾箱',labelKey:'trash.title',icon:icon('trash'),action:'openTrash()',selected:surface === 'trash',className:'rail-trash'})}</nav>`;
  }

  function footer({account = ''}) {
    return `<div class="rail-bottom"><div class="rail-account-card">${account}</div></div>`;
  }







  let tabsObserver, tabsScroller, tabsScrollState;
  let restoredActiveTab = false;
  function scrollWindowTabs(event) {
    const scroller = event.currentTarget;
    if (event.ctrlKey || event.shiftKey || event.deltaX || !event.deltaY || scroller.scrollWidth <= scroller.clientWidth) return;
    const before = scroller.scrollLeft;
    scroller.scrollLeft += event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? scroller.clientWidth : 1);
    if (scroller.scrollLeft !== before) event.preventDefault();
  }

  function syncTabOpening(scroller) {
    if (!scroller) return;
    const tab = scroller.querySelector('.workspace-tab.on')?.getBoundingClientRect();
    const start = tab ? tab.left - scroller.getBoundingClientRect().left + scroller.scrollLeft : 0;
    scroller.style.setProperty('--tab-start', start + 'px');
    scroller.style.setProperty('--tab-end', (start + (tab?.width || 0)) + 'px');
  }

  function syncWindowTabs() {
    const scroller = global.document?.querySelector('#rgWorkspaceTabs .workspace-tabs-scroll');
    const prior = tabsScrollState;
    tabsScrollState = null;
    tabsScroller = scroller;
    tabsObserver?.disconnect();
    if (!scroller) return;
    const activeKey = (scroller.querySelector('.workspace-tab.on')?.dataset?.workspaceDisplayKey||scroller.querySelector('.workspace-tab.on')?.dataset?.workspaceKey);
    // Selecting a window already in the header must retain the user's scroll.
    const preserveScroll = prior && (prior.activeKey === activeKey || prior.keys.includes(activeKey));
    if (preserveScroll) scroller.scrollLeft = prior.left;
    const labels = [...scroller.querySelectorAll('.workspace-tab-label')];
    const syncLabels = () => labels.forEach(label => {
      label.classList.toggle('is-overflowing', label.scrollWidth > label.clientWidth);
    });
    const revealActive = () => {
      const tab = scroller.querySelector('.workspace-tab.on');
      if (!tab) return;
      const item = tab.getBoundingClientRect(), viewport = scroller.getBoundingClientRect();
      if (!item.width || !viewport.width) return;
      if (item.left < viewport.left) scroller.scrollLeft += item.left - viewport.left - 10;
      else if (item.right > viewport.right) scroller.scrollLeft += item.right - viewport.right + 10;
      // The startup placeholder can have a different tab order or viewport from the restored header.
      if (!scroller.querySelector('.workspace-tabs-list[data-pending]')) restoredActiveTab = true;
    };
    syncLabels();
    syncTabOpening(scroller);
    if (!restoredActiveTab || !preserveScroll) revealActive();
    let viewportWidth = scroller.clientWidth;
    global.document.fonts?.ready.then(() => {
      if (tabsScroller === scroller) syncLabels();
    });
    if (global.ResizeObserver) {
      tabsObserver = new ResizeObserver(entries => {
        syncLabels();
        syncTabOpening(scroller);
        if (entries.some(entry => entry.target === scroller) && scroller.clientWidth !== viewportWidth) {
          viewportWidth = scroller.clientWidth;
          if (!restoredActiveTab || !preserveScroll) revealActive();
        }
      });
      tabsObserver.observe(scroller);
      labels.forEach(label => tabsObserver.observe(label));
    }
  }

  const fixedTabTitles = Object.freeze({trash:"trash.title", "docs:list":"shell.documents", "chat:new":"shell.newChat", "chat:new:create-employee":"shell.newChat", "pipeline:draft":"shell.newPipeline", "design-system":"shell.designSystem"});

  function windowTabs(rows, activeKey, icon, renderIcon = row => icon(row.icon), options = {}) {
    const pending = options.pending === true;
    const priorScroller = global.document?.querySelector?.('#rgWorkspaceTabs .workspace-tabs-scroll');
    // Capture before the host replaces the header. Detached scroll nodes lose their offset.
    if (priorScroller && (priorScroller === tabsScroller || !tabsScrollState)) {
      tabsScrollState = {
        left: priorScroller.scrollLeft,
        activeKey: (priorScroller.querySelector('.workspace-tab.on')?.dataset?.workspaceDisplayKey||priorScroller.querySelector('.workspace-tab.on')?.dataset?.workspaceKey),
        keys: [...priorScroller.querySelectorAll('.workspace-tab')].map(tab => tab.dataset.workspaceDisplayKey||tab.dataset.workspaceKey)
      };
    }
    if (global.requestAnimationFrame) global.requestAnimationFrame(() => {
      if (global.document?.querySelector('#rgWorkspaceTabs .workspace-tabs-scroll') !== tabsScroller) syncWindowTabs();
    });
    return `<div class="workspace-tabs" role="tablist" aria-label="工作区标签页" data-app-i18n-aria-label="shell.workspaceTabs"><div class="workspace-tabs-scroll" onwheel="RunTeamsShell.scrollWindowTabs(event)"><div class="workspace-tabs-list"${pending ? ' data-pending' : ''} onkeydown="RunTeamsShell.moveWindowTab(event)">${rows.map((row, index) => {
      const active = row.key === activeKey, key = escape(row.key), displayKey = escape(row.displayKey||row.key), title = escape(row.title);
      const titleKey = row.titleKey || (Object.hasOwn(fixedTabTitles, row.key) ? fixedTabTitles[row.key] : ""), labelId = `workspace-tab-label-${index}`;
      const rowEvents = pending ? '' : 'onpointerdown="workspaceTabPointerDown(event,this.dataset.workspaceKey)" oncontextmenu="workspaceTabContextMenu(event,this.dataset.workspaceKey)"';
      // Padding belongs to the visible tab. Replay its real button so save
      // protection, keyboard activation and drag suppression share one path.
      const rowClick = pending && options.navigationReady !== true ? '' : `onclick="if(!event.target.closest('button'))this.querySelector('.workspace-tab-main')?.click()"`;
      const mainAction = pending && options.navigationReady !== true ? 'disabled' : 'onclick="if(workspaceTabClickSuppressed(event))return;activateWorkspaceWindow(this.dataset.workspaceKey)"';
      const closeAction = pending ? 'disabled' : 'onclick="event.stopPropagation();closeWorkspaceWindow(this.parentElement.dataset.workspaceKey)"';
      return `<div class="workspace-tab ${active ? 'on' : ''}" data-workspace-key="${key}" data-workspace-display-key="${displayKey}" ${rowEvents} ${rowClick}>${active ? '<span class="workspace-tab-bridge" aria-hidden="true"></span>' : ''}<button type="button" role="tab" aria-selected="${active}" class="workspace-tab-main" data-workspace-key="${key}" title="${title}"${titleKey ? ` data-app-i18n-title="${escape(titleKey)}"` : ""} ${mainAction}><span class="workspace-tab-icon" aria-hidden="true">${renderIcon(row)}</span><span id="${labelId}" class="workspace-tab-label"${titleKey ? ` data-app-i18n="${escape(titleKey)}"` : ""}>${title}</span></button>${rows.length > 1 ? `<button type="button" class="workspace-tab-close" aria-labelledby="${labelId}-close ${labelId} ${labelId}-type" ${closeAction}>${icon('x')}<span class="sr-only" id="${labelId}-close" data-app-i18n="shell.closeNamedTabPrefix">关闭</span><span class="sr-only" id="${labelId}-type" data-app-i18n="shell.closeNamedTabSuffix">标签页</span></button>` : ''}</div>`;
    }).join('')}<button type="button" class="workspace-new" aria-label="新建标签页" title="新建标签页" data-app-i18n-aria-label="shell.newTab" data-app-i18n-title="shell.newTab" ${pending ? 'disabled' : 'onclick="openDefaultWorkspace()"'}>＋</button></div></div></div>`;
  }

  function patchWindowTabs(host, markup) {
    if (!host) return;
    const next = host.ownerDocument.createElement('div');
    next.innerHTML = markup;
    global.RunTeamsLocale?.apply(next);
    const list = host.querySelector('.workspace-tabs-list');
    const nextList = next.querySelector('.workspace-tabs-list');
    const current = list && [...list.querySelectorAll('.workspace-tab')];
    const incoming = nextList && [...nextList.querySelectorAll('.workspace-tab')];
    // Membership/order changes use the existing scroll restoration path. A
    // selection or metadata update keeps the scroller, buttons and images alive.
    if (!current || !incoming || current.length !== incoming.length ||
        current.some((tab, i) => (tab.dataset.workspaceDisplayKey||tab.dataset.workspaceKey) !== (incoming[i].dataset.workspaceDisplayKey||incoming[i].dataset.workspaceKey))) {
      const focused = host.ownerDocument.activeElement;
      const restoreFocus = host.contains(focused);
      const focusedKey = focused?.closest('.workspace-tab')?.dataset.workspaceKey;
      host.innerHTML = markup;
      syncWindowTabs();
      if (restoreFocus) {
        const tab = [...host.querySelectorAll('.workspace-tab')].find(item => item.dataset.workspaceKey === focusedKey);
        const control = focused.matches('.workspace-new') ? host.querySelector('.workspace-new') :
          tab?.querySelector(focused.matches('.workspace-tab-close') ? '.workspace-tab-close' : '.workspace-tab-main');
        (control || host.querySelector('.workspace-tab-main[aria-selected="true"]'))?.focus({preventScroll:true});
      }
      return;
    }
    const attributes = (target, source) => {
      for (const attr of [...target.attributes]) if (!source.hasAttribute(attr.name)) target.removeAttribute(attr.name);
      for (const attr of source.attributes) if (target.getAttribute(attr.name) !== attr.value) target.setAttribute(attr.name, attr.value);
    };
    attributes(list, nextList);
    current.forEach((tab, i) => {
      const source = incoming[i];
      attributes(tab, source);
      for (const selector of ['.workspace-tab-main', '.workspace-tab-label', '.workspace-tab-icon', '.workspace-tab-close', '.workspace-tab-bridge']) {
        const target = tab.querySelector(selector), desired = source.querySelector(selector);
        if (!desired) { target?.remove(); continue; }
        if (!target) { tab.insertBefore(desired.cloneNode(true), selector === '.workspace-tab-bridge' ? tab.firstChild : null); continue; }
        attributes(target, desired);
        if (selector === '.workspace-tab-label') {
          if (target.textContent !== desired.textContent) target.textContent = desired.textContent;
        } else if (selector === '.workspace-tab-icon' || selector === '.workspace-tab-close') {
          if (target.innerHTML !== desired.innerHTML) target.innerHTML = desired.innerHTML;
        }
      }
    });
    attributes(list.querySelector('.workspace-new'), nextList.querySelector('.workspace-new'));
    syncWindowTabs();
  }

  function workspaceHeading(title, attributes, trailing = '', editable = false) {
    const name = escape(title);
    const content = editable ? `<span class="workspace-heading-label">${name}</span><svg class="i workspace-heading-pencil" aria-hidden="true"><use href="#i-edit"></use></svg>` : name;
    return `<span class="conversation-panel-heading"><span class="conversation-panel-title-wrap"><h2 id="conversation_panel_title" class="conversation-panel-name pipeline-title${editable ? ' workspace-heading-editable' : ''}"${attributes}>${content}</h2>${trailing}</span></span>`;
  }

  function headerAction({label,labelKey,icon,action,className='',selected=false,disabled=false,menu=false}) {
    const translation=labelKey?` data-app-i18n="${escape(labelKey)}"`:'';
    return `<button type="button" class="conversation-header-action shared-header-action${className?' '+escape(className):''}${selected?' on':''}" aria-label="${escape(label)}"${labelKey?` data-app-i18n-aria-label="${escape(labelKey)}"`:''} aria-expanded="${selected}" aria-pressed="${selected}"${menu?' aria-haspopup="menu"':''} onclick="${escape(action)}"${disabled?' disabled':''}>${icon}<span${translation}>${escape(label)}</span></button>`;
  }

  function pageHeader(identity, actions, employee) {
    return `<header class="conversation-panel-header${employee ? ' employee-desk' : ''}">${identity}${actions}</header>`;
  }

  // Compare generated markup. Live DOM can contain translated text, an open
  // disclosure, or a selection that must survive an unrelated render.
  function patchSections(root, before, after, sections) {
    if (!root || !before) return false;
    const parse = html => {
      const template = document.createElement('template');
      template.innerHTML = html;
      return template.content;
    };
    const previous = parse(before), next = parse(after), updates = [];
    for (const [selector, attribute] of sections) {
      const oldNodes = previous.querySelectorAll(selector), newNodes = next.querySelectorAll(selector);
      if (oldNodes.length !== newNodes.length) return false;
      const liveNodes = root.querySelectorAll(selector);
      for (let i = 0; i < oldNodes.length; i++) {
        const old = oldNodes[i], fresh = newNodes[i];
        if (old.isEqualNode(fresh)) continue;
        const live = liveNodes[i];
        if (liveNodes.length !== oldNodes.length || live.tagName !== old.tagName) return false;
        if (attribute) {
          const value = fresh.getAttribute(attribute);
          if (old.getAttribute(attribute) === value) continue;
          const sync = node => value === null ? node.removeAttribute(attribute) : node.setAttribute(attribute, value);
          sync(old);
          updates.push(() => sync(live));
        } else {
          old.replaceWith(fresh.cloneNode(true));
          updates.push(() => live.replaceWith(fresh));
        }
      }
    }
    // Structural changes, including a switch to another chat, use the full render.
    if (!previous.isEqualNode(next)) return false;
    for (const update of updates) update();
    return true;
  }

  function frame({classes = '', columns, railEdge, drawerWidth = '0px', detailOpen = false, rail, tabs, head, content, drawer, controls}) {
    return `<div class="body product-shell ${escape(classes)}" id="rgBody" data-drawer-width="${escape(drawerWidth)}" data-detail-open="${detailOpen}" style="grid-template-columns:${escape(columns)};--rail-edge-x:${escape(railEdge)}">${rail}${tabs}${head}${content}${drawer}${controls}</div>`;
  }

  function accountEntry({icon,...options}){if(typeof global.RunTeamsHost.shell.entry==='function')return global.RunTeamsHost.shell.entry({icon,...options});return `<div class="railfoot-wrap rail-settings-entry">${navigationItem({label:'设置',labelKey:'shell.settingsTitle',icon:icon('settings'),action:"openSettingsPage('general',{returnFocus:this})",className:'rail-settings-button'})}</div>`;}
  global.RunTeamsShell = Object.freeze({navigationItem, historyActions, commandShortcut, settingsToolbar, modeTabs, moveMode, moveWindowTab, topActions, collapsedActions, syncHistoryControls, recordNavigation, goHistory, setHistoryGuard, trashEntry, footer, accountEntry, windowTabs, syncTabOpening, patchWindowTabs, syncWindowTabs, scrollWindowTabs, workspaceHeading, headerAction, pageHeader, frame, patchSections});
  if (global.history && global.location) {
    navigationState();
    global.addEventListener('popstate', handleHistoryChange);
    if (global.chrome?.webview) {
      global.addEventListener('keydown', historyShortcut);
      document.addEventListener('load', event => {
        if (event.target.matches?.('iframe[data-rich-token]')) event.target.contentDocument?.addEventListener('keydown', historyShortcut);
      }, true);
    }
  }
})(window);
