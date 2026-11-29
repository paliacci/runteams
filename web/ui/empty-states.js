/* Shared card illustrations for empty content and unavailable assets. */
window.RunTeamsEmptyStates = (() => {
  const outline = 'var(--rt-illustration-outline)';
  const detail = 'var(--rt-illustration-detail)';
  const surface = 'var(--rt-illustration-paper)';
  const tint = 'var(--rt-illustration-accent)';
  const marks = Object.freeze({
    search: '<circle cx="14" cy="14" r="7"/><path d="m19 19 6 6"/>',
    plus: '<path d="M16 8v16M8 16h16"/>',
    check: '<path d="m8 16 5 5 11-11"/>',
    clock: '<circle cx="16" cy="16" r="10"/><path d="M16 10v6l4 3"/>',
    spark: '<path d="M16 6c1 6 4 9 10 10-6 1-9 4-10 10-1-6-4-9-10-10 6-1 9-4 10-10Z"/>',
    lock: '<rect x="8" y="14" width="16" height="12" rx="3"/><path d="M12 14v-4a4 4 0 0 1 8 0v4m-4 5v2"/>',
    upload: '<path d="M16 23V7m-6 6 6-6 6 6M8 23v3h16v-3"/>',
    person: '<circle cx="16" cy="11" r="4.5"/><path d="M7 25c0-4 4-7 9-7s9 3 9 7"/>',
    message: '<path d="M7 8h18v12H14l-5 4v-4H7zM11 12h10m-10 4h7"/>',
    info: '<path d="M16 9v8m0 5h.01"/>',
  });

  function illustration(foreground, badge = '', compact) {
    const scene = `<ellipse cx="140" cy="98" rx="94" ry="65" fill="var(--rt-illustration-halo)" opacity=".55"/>
      <ellipse cx="141" cy="166" rx="78" ry="5" fill="var(--rt-illustration-shadow)" opacity=".12"/>
      <g transform="rotate(-9 126 89)">
        <rect x="74" y="33" width="108" height="118" rx="10" fill="var(--rt-illustration-back)" stroke="${outline}" stroke-width="1.4"/>
        <path d="M88 50h23m-23 13h55M88 128h24" stroke="${detail}" stroke-width="2" opacity=".26"/>
      </g>
      ${foreground}
      ${badge ? `<circle cx="207" cy="123" r="28" fill="${tint}" stroke="${outline}" stroke-width="1.5"/>
      <circle cx="207" cy="123" r="21" fill="${surface}"/>
      <g transform="translate(191 107)" stroke="${outline}" stroke-width="1.75">${badge}</g>` : ''}
      <path d="M53 92v10m-5-5h10M227 42v8m-4-4h8" stroke="${detail}" stroke-width="1.4" opacity=".48"/>
      <circle cx="230" cy="68" r="3" fill="${outline}" opacity=".30"/>
      <circle cx="65" cy="130" r="2.5" fill="${outline}" opacity=".24"/>`;
    const content = compact ? `<g data-illustration-full="">${scene}</g>
      <g data-illustration-compact="" display="none" transform="scale(${280 / 96})">${compact}</g>` : scene;
    return `<svg data-rt-illustration="" aria-hidden="true" focusable="false" xmlns="http://www.w3.org/2000/svg" width="280" height="184" viewBox="0 0 280 184" fill="none" stroke-linecap="round" stroke-linejoin="round">${content}</svg>`;
  }

  function card(motif, badge, compact) {
    return illustration(`<g transform="rotate(5 146 101)">
      <rect x="86" y="45" width="115" height="111" rx="10" fill="${surface}" stroke="${outline}" stroke-width="1.6"/>
      <path d="M87 67h113" stroke="var(--rt-illustration-divider)"/>
      <circle cx="98" cy="56" r="2" fill="${outline}" opacity=".46"/>
      <circle cx="106" cy="56" r="2" fill="${outline}" opacity=".25"/>
      <rect x="98" y="78" width="41" height="41" rx="7" fill="${tint}"/>
      <g transform="translate(102.5 82.5)" stroke="${outline}" stroke-width="1.7">${motif}</g>
      <path d="M150 86h36m-36 10h26m-26 10h29M100 132h75m-75 10h58" stroke="${detail}" stroke-width="2.4" opacity=".32"/>
    </g>`, badge, compact);
  }

  // At 96px, level edges and wider gaps keep the foreground readable.
  const compactBackdrop = `
    <ellipse cx="48" cy="32" rx="30" ry="21" fill="var(--rt-illustration-halo)" opacity=".40"/>
    <ellipse cx="48" cy="53" rx="22" ry="2" fill="var(--rt-illustration-shadow)" opacity=".10"/>`;
  const compactCalendar = `${compactBackdrop}
    <rect x="28" y="13" width="42" height="33" rx="5" fill="${tint}" opacity=".60"/>
    <rect x="22.5" y="17.5" width="43" height="33" rx="5" fill="${surface}" stroke="${outline}" stroke-opacity=".84"/>
    <path d="M23 27.5h42" stroke="${detail}" opacity=".36"/>
    <rect x="28" y="32" width="16" height="13" rx="3" fill="${tint}"/>
    <path d="M31.5 36.5h9m-9 0v5h9v-5m-7 0v-2m5 2v-2M49.5 35.5h9m-9 5h5" stroke="${outline}" stroke-opacity=".80"/>
    <circle cx="66.5" cy="42.5" r="8" fill="${tint}" stroke="${outline}" stroke-opacity=".84"/>
    <path d="M66.5 38.5v4l2.5 1.5" stroke="${outline}" stroke-opacity=".84"/>`;
  const compactDocuments = `${compactBackdrop}
    <rect x="29" y="13" width="43" height="32" rx="5" fill="${tint}" opacity=".58"/>
    <path d="M40.5 18.5h13l5 5v16h-18z" fill="${surface}" stroke="${outline}" stroke-opacity=".84"/>
    <path d="M53.5 18.5v5h5m-14 4h8" stroke="${detail}" opacity=".50"/>
    <path d="M25.5 30.5h13l3 3h24a3 3 0 0 1 3 3v10a4 4 0 0 1-4 4h-37a4 4 0 0 1-4-4v-13a3 3 0 0 1 2-3z" fill="${surface}" stroke="${outline}" stroke-opacity=".84"/>
    <rect x="27" y="37" width="38" height="10" rx="2" fill="${tint}"/>
    <path d="M42.5 42.5h8" stroke="${detail}" opacity=".54"/>`;

  const file = '<path d="M9 5h10l5 5v16H9zM19 5v6h5m-11 5h7m-7 5h5"/>';
  const folder = '<path d="M5 11h9l3 3h10l-3 11H7L5 11Zm3 0V7h8l3 3h5v4"/>';
  const checklist = '<rect x="7" y="6" width="18" height="21" rx="3"/><path d="m10 13 2 2 3-4m-5 10 2 2 3-4m3-5h4m-4 8h4"/>';
  const team = '<rect x="12" y="5" width="8" height="7" rx="2"/><rect x="4" y="20" width="8" height="7" rx="2"/><rect x="20" y="20" width="8" height="7" rx="2"/><path d="M16 12v4m-8 4v-4h16v4"/>';
  const calendar = '<rect x="5" y="8" width="22" height="18" rx="3"/><path d="M5 14h22M11 5v6m10-6v6m-10 7h2m4 0h2m-8 4h2m4 0h2"/>';
  const box = '<path d="m5 11 11-5 11 5v13l-11 5-11-5zm0 0 11 5 11-5m-11 5v13m-5-20 11 5"/>';
  const bin = '<path d="M7 10h18m-2 0-1 16H10L9 10m4 0V6h6v4m-5 4v8m4-8v8"/>';
  const devices = `<g transform="rotate(-4 142 101)" stroke="${outline}">
    <rect x="84" y="57" width="109" height="70" rx="9" fill="${surface}" stroke-width="1.6"/>
    <rect x="93" y="66" width="91" height="48" rx="4" fill="${tint}" stroke="none"/>
    <path d="M125 143h43m-31-16-3 16m21-16 3 16M105 81h49m-49 10h35" stroke-width="2" opacity=".56"/>
    <rect x="169" y="82" width="36" height="67" rx="7" fill="${surface}" stroke-width="1.6"/>
    <rect x="174" y="91" width="26" height="45" rx="3" fill="${tint}" stroke="none"/>
    <path d="M183 142h8" stroke-width="1.6"/>
  </g>`;

  const art = {
    missingAsset: card(file, marks.search),
    employeeChoices: card(marks.person, marks.plus),
    railEmployees: card(marks.person),
    records: card(checklist),
    documents: illustration(`<g transform="rotate(4 145 103)" stroke="${outline}">
      <path d="M91 82a7 7 0 0 1 7-7h27l10 9h52a7 7 0 0 1 7 7v46H91Z" fill="${tint}" stroke-width="1.6"/>
      <path d="M120 58h37l13 13v39h-50z" fill="${surface}" stroke-width="1.6"/>
      <path d="M157 58v14h13m-41 9h28m-28 9h17" stroke-width="2" opacity=".50"/>
      <path d="M93 99h101a6 6 0 0 1 6 7l-7 34a7 7 0 0 1-7 6h-83a7 7 0 0 1-7-6l-9-34a6 6 0 0 1 6-7Z" fill="${surface}" stroke-width="1.6"/>
      <path d="M94 104h99l-7 35h-83Z" fill="${tint}" stroke="none" opacity=".72"/>
      <path d="M132 123h24" stroke-width="2" opacity=".60"/>
    </g>`, '', compactDocuments),
    archive: card(box),
    employeeVersions: card(file, marks.clock),
    responsibilities: card(checklist, marks.check),
    channels: card('<path d="m12 10-6 6 6 6m8-12 6 6-6 6m-3-12-2 12"/>'),
    skills: card(marks.spark),
    skillAuthor: card(marks.spark, marks.plus),
    documentsSearch: card(folder, marks.search),
    skillsSearch: card(marks.spark, marks.search),
    globalSearch: card('<path d="M5 8h22M5 16h17M5 24h13"/><circle cx="26" cy="24" r="2"/>', marks.search),
    trash: card(bin),
    automations: card(calendar, marks.clock, compactCalendar),
    mobileGuest: illustration(devices, marks.person),
    devices: illustration(devices, marks.plus),
    // Native screens use the same artwork without a web empty-state entry.
    teams: card(team),
    activity: card(checklist, marks.check),
    desktopOffline: illustration(devices),
    workspaceAccess: card(team, marks.lock),
  };

  const titles = {
    missingAsset: "未找到此资产",
    employeeChoices: "暂无可添加的员工",
    railEmployees: "还没有员工",
    trash: "垃圾箱是空的",
    archive: "文件包里没有文件",
    documentsSearch: "\u6ca1\u6709\u5339\u914d\u7684\u6587\u6863",
    skillsSearch: "\u6ca1\u6709\u5339\u914d\u7684\u6280\u80fd",
    globalSearch: "未找到相关结果",
    skillAuthor: "你想创建什么技能？",
    employeeVersions: "尚无已发布版本",
    automations: "还没有自动化",
    documents: '还没有文档',
    skills: '还没有自己的技能',
    records: '还没有工作记录',
    channels: '还未连接模型渠道',
    responsibilities: '尚未选用工作技能'
  };
  function markup(kind, {hidden = false, title: titleOverride, titleKey} = {}) {
    if (!Object.hasOwn(titles,kind)) return '';
    const escape=value=>String(value).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
    const title=titleOverride===undefined?titles[kind]:escape(titleOverride);
    return `<div class="rt-empty-state rt-empty-state--${kind}" data-empty-state="${kind}"${kind === 'skills' ? ' data-skills-empty' : ''}${hidden ? ' hidden' : ''} role="status"><div class="rt-empty-state-art">${artwork(kind)}</div><div class="rt-empty-state-copy"><b${titleKey?` data-app-i18n="${escape(titleKey)}"`:""}>${title}</b></div></div>`;
  }
  function artwork(kind){return Object.hasOwn(art,kind)?art[kind]:'';}
  function register(entries){for(const [kind,value] of Object.entries(entries)){if(Object.hasOwn(titles,kind)||typeof value.title!=='string'||typeof value.art!=='string')throw Error('Invalid empty-state contribution: '+kind);titles[kind]=value.title;art[kind]=value.art;}}
  return Object.freeze({markup,artwork,register,illustration,card,marks});
})();
