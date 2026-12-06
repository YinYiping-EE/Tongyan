(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const $$ = selector => [...document.querySelectorAll(selector)];
  const params = new URLSearchParams(location.search);
  const view = 'discover';
  const liveHome = document.body.hasAttribute('data-live-home');
  const capture = params.get('capture') === '1';
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let mode = (params.get('mode') === 'knowledge' || params.get('view') === 'knowledge') ? 'knowledge' : 'projects';
  let busy = false;
  let toastTimer;
  const saved = new Set(window.TongyanStore.get().saved);
  const i18n = window.TongyanI18n;
  const iconPaths = {
    sparkles:'<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z"/><path d="m20 2 .6 1.4L22 4l-1.4.6L20 6l-.6-1.4L18 4l1.4-.6L20 2Z"/>',
    compass:'<circle cx="12" cy="12" r="8.5"/><path d="m16 8-2.5 5.5L8 16l2.5-5.5L16 8Z"/>',
    book:'<path d="M12 6v15M3 4c3-1 6 0 9 2 3-2 6-3 9-2v15c-3-1-6 0-9 2-3-2-6-3-9-2V4Z"/>',
    'arrow-up-right':'<path d="M6 18 18 6M6 6h12v12"/>',
    'arrow-right':'<path d="M4 12h16m-6-6 6 6-6 6"/>',
    'chevron-down':'<path d="m6 9 6 6 6-6"/>',
    check:'<path d="m5 12 4 4L19 6"/>',
    shield:'<path d="m12 3 8 3v6c0 4-4 7-8 9-4-2-8-5-8-9V6l8-3Z"/><path d="m8 12 3 3 5-6"/>',
    rotate:'<path d="M4 9a8 8 0 1 1 0 6M4 4v5h5"/>',
    search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    people:'<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M16 4a3 3 0 0 1 0 6m3 11v-3a6 6 0 0 0-3-5"/>',
    message:'<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5h-3L3 22l2-6.5v-3A8.5 8.5 0 1 1 21 11.5Z"/><path d="M8 10h8m-8 4h5"/>',
    info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.2"/>',
    layers:'<path d="m12 3 10 5-10 5L2 8l10-5Zm-10 9 10 5 10-5M2 16l10 5 10-5"/>',
    close:'<path d="m6 6 12 12M6 18 18 6"/>',
    leaf:'<path d="M20 3c0 8-1 15-9 15a7 7 0 0 1-7-7c0-6 7-7 16-8Z"/><path d="M3 21 16 8m-6 6h5m-5 0V9"/>',
    browser:'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 9h18M7 6.5h.1m3 0h.1M7 13h4v4H7zM14 13h3m-3 4h3"/>',
    cpu:'<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 9h6v6H9zM9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/>',
    bookmark:'<path d="M6 4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v17l-6-4-6 4V4Z"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    calendar:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  };
  const icon = name => `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24">${iconPaths[name] || iconPaths.sparkles}</svg>`;
  function hydrateIcons(root = document) {
    root.querySelectorAll('[data-icon]').forEach(el => { el.innerHTML = icon(el.dataset.icon); });
  }
  if (liveHome) document.addEventListener('tongyan:home-render', event => hydrateIcons(event.detail));
  const projects = window.TongyanData.projects;
  const prompts = {
    projects:[['Python 新手能参加什么？','我会 Python，每周可以投入 6 小时，想参加接收新手的 AI 项目。'],['想试试 Web 开发','我了解 HTML 和 CSS，每周能投入 6 小时，想参加 Web 开发项目。'],['每周只有 4 小时','我有 C 语言和电路基础，每周能投入 4 小时，想试试嵌入式项目。']],
    knowledge:[['加入 AI 项目要准备什么？','我只有 Python 基础，参加植物识别项目要准备什么？'],['新手能从哪些任务开始？','新手参加植物识别项目，可以从哪些任务开始？'],['如何判断项目适不适合我？','如何判断植物识别项目适不适合我？']],
  };
  if (liveHome) prompts.knowledge = [
    ['数据项目怎么开始？', '第一次做数据类科研，应该怎么开始？'],
    ['Web 新手做什么？', '第一次加入 Web 项目，可以先做什么？'],
    ['嵌入式项目怎么准备？', '第一次参加嵌入式项目，要提前准备什么？'],
  ];
  const input = $('#ai-input');
  // Suggestions are placeholders only: never write animation text to the draft.
  let suggestionTimer;
  let suggestionIndex = 0;
  function stopSuggestions() { clearTimeout(suggestionTimer); }
  function startSuggestions(reset = false) {
    stopSuggestions();
    if (reset) suggestionIndex = 0;
    if (input.value || document.activeElement === input) {
      input.placeholder = i18n.text('输入你的问题，或点击下方建议');
      return;
    }
    const suggestions = prompts[mode].map(([,question]) => i18n.text(question));
    if (capture || reducedMotion.matches) { input.placeholder = suggestions[0]; return; }
    if (document.hidden) return;
    let letters = [...suggestions[suggestionIndex % suggestions.length]];
    let length = 0;
    let deleting = false;
    input.placeholder = '';
    function tick() {
      if (input.value || document.activeElement === input || document.hidden) return;
      length += deleting ? -1 : 1;
      input.placeholder = letters.slice(0, length).join('');
      let delay = deleting ? 18 : (i18n.language === 'en' ? 32 : 65);
      if (!deleting && length === letters.length) { deleting = true; delay = 2200; }
      else if (deleting && length === 0) {
        deleting = false;
        suggestionIndex = (suggestionIndex + 1) % suggestions.length;
        letters = [...suggestions[suggestionIndex]];
        delay = 350;
      }
      suggestionTimer = setTimeout(tick, delay);
    }
    suggestionTimer = setTimeout(tick, 400);
  }
  input.addEventListener('focus', () => { stopSuggestions(); input.placeholder = i18n.text('输入你的问题，或点击下方建议'); });
  input.addEventListener('input', () => { stopSuggestions(); });
  input.addEventListener('compositionstart', stopSuggestions);
  input.addEventListener('blur', () => startSuggestions());
  document.addEventListener('visibilitychange', () => { if (document.hidden) stopSuggestions(); else startSuggestions(); });
  document.addEventListener('tongyan:languagechange', () => startSuggestions(true));
  reducedMotion.addEventListener('change', () => startSuggestions(true));
  function renderPrompts() {
    $('#prompt-list').innerHTML = prompts[mode].map(([label], index) => `<button type="button" data-prompt="${index}">${label}${icon('arrow-up-right')}</button>`).join('');
    $$('#prompt-list button').forEach(button => { button.style.display='inline-flex'; button.style.alignItems='center'; button.style.gap='5px'; button.querySelector('svg').style.width='12px'; button.querySelector('svg').style.height='12px'; });
    i18n.localize($('#prompt-list'));
  }
  function setMode(next) {
    mode = next;
    $$('[data-mode]').forEach(button => {
      const selected = button.dataset.mode === mode;
      button.classList.toggle('selected', selected);
      button.setAttribute('aria-pressed', String(selected));
    });
    $('#ask-label').textContent = mode === 'projects' ? '开始探索' : '提问同研';
    $('#composer-label-text').textContent = mode === 'projects'
      ? (liveHome ? '你想做什么项目？' : '描述你的基础与时间')
      : liveHome ? '你想问同研什么？' : '输入项目名称与问题';
    if (liveHome) {
      $('#ai-form').dataset.assistantMode = mode;
      $('#ai-note').lastChild.textContent = mode === 'projects'
        ? '可以说说兴趣或技能，每周投入时间选填。' : '可直接提问。登录后获取 AI 解答，回答下方可以继续追问。';
      const conversation = $('#ai-response');
      conversation.hidden = mode === 'projects' || !conversation.childElementCount;
    }
    renderPrompts();
    i18n.localize($('.hero-content'));
    startSuggestions(true);
  }
  document.body.dataset.view = view;
  $(`[data-nav="${view}"]`).setAttribute('aria-current', 'page');
  $('#discover-view').hidden = view !== 'discover';
  $('.partner-strip').hidden = true;
  setMode(mode);
  function renderProjects() {
    if (liveHome) return;
    const beginner = $('#beginner-filter').getAttribute('aria-pressed') === 'true';
    const direction = $('#direction-filter').value;
    const time = $('#time-filter').value;
    const filtered = projects.filter(project => (!beginner || project.beginner) && (direction === 'all' || project.direction === direction) && (time === 'all' || project.hours <= Number(time)));
    $('#project-count').textContent = `${filtered.length} 个示例项目`;
    $('#empty-state').hidden = filtered.length > 0;
    $('#project-grid').innerHTML = filtered.map(project => `<article class="project-card" data-card="${project.id}">
      <button class="project-cover" type="button" data-project="${project.id}">
        <img src="./assets/projects/${project.id}.webp" alt="" width="640" height="480" decoding="async">
        <span class="sr-only">${project.title}</span>
      </button>
      <div class="recommendation-info">
        <div class="recommendation-title">
          <h3>${project.title}</h3>
          <button class="bookmark" type="button" data-save="${project.id}" aria-pressed="${saved.has(project.id)}" aria-label="${saved.has(project.id)?'取消收藏':'收藏'}${project.title}">${icon('bookmark')}</button>
        </div>
        <p class="club-name">${icon('people')}${project.club}</p>
        <p class="recommendation-deadline">${icon('clock')}${project.deadline} 截止 · 示例</p>
        <div class="project-topics">
          <span>接收新手</span>
          ${project.tags.map(tag => `<span>${tag}</span>`).join('')}
        </div>
        <details class="recommendation-detail">
          <summary>${project.id === 'plant' ? '推荐理由 · 基于示例画像' : '探索提示'}</summary>
          <p>${project.reason}</p>
        </details>
        <div class="recommendation-footer">
          <span>每周 ${project.hours} 小时</span>
          <button class="text-button" type="button" data-project="${project.id}">查看项目${icon('arrow-up-right')}</button>
        </div>
      </div>
    </article>`).join('');
    i18n.localize($('#discover-view'));
  }
  renderProjects();
  hydrateIcons();
  function notify(text) {
    clearTimeout(toastTimer);
    $('#toast').textContent = text;
    i18n.localize($('#toast'));
    $('#toast').hidden = false;
    toastTimer = setTimeout(() => { $('#toast').hidden = true; }, 3200);
  }
  function resetFilters() {
    $('#direction-filter').value = 'all';
    $('#time-filter').value = 'all';
    $('#beginner-filter').setAttribute('aria-pressed','true');
    $('#beginner-filter').classList.add('active');
    renderProjects();
  }
  $('#filter-form').addEventListener('submit', event => event.preventDefault());
  $('#filter-form').addEventListener('reset', event => { event.preventDefault(); resetFilters(); });
  $('#empty-reset').addEventListener('click', resetFilters);
  $('#direction-filter').addEventListener('change', renderProjects);
  $('#time-filter').addEventListener('change', renderProjects);
  $('#beginner-filter').addEventListener('click', event => {
    const button = event.currentTarget;
    const selected = button.getAttribute('aria-pressed') !== 'true';
    button.setAttribute('aria-pressed', String(selected));
    button.classList.toggle('active', selected);
    renderProjects();
  });
  const dialog = $('#detail-dialog');
  function openDialog(kicker, body) {
    $('#dialog-kicker').textContent = kicker;
    $('#dialog-body').innerHTML = body;
    i18n.localize(dialog);
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    const title = $('#dialog-title');
    if (title) { title.tabIndex = -1; title.focus({preventScroll:true}); }
  }
  $('#dialog-close').addEventListener('click', () => dialog.close());
  if (liveHome) {
    let sourceFocus;
    document.addEventListener('tongyan:experience-source', ({ detail: { render, link } }) => {
      sourceFocus = { link, entry: link.closest('[data-experience-entry]'), render };
      const { label, markup } = render();
      openDialog(label, markup);
    });
    document.addEventListener('tongyan:languagechange', () => {
      if (!dialog.open || !sourceFocus) return;
      const { label, markup } = sourceFocus.render();
      openDialog(label, markup);
    });
    dialog.addEventListener('close', () => {
      if (!sourceFocus) return;
      const { link, entry } = sourceFocus;
      sourceFocus = null;
      (link.isConnected ? link : entry?.querySelector('[data-toggle-experience]'))?.focus();
    });
  }
  dialog.addEventListener('click', event => { if (event.target === dialog) { const rect = dialog.getBoundingClientRect(); if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close(); } });
  function showProject(id) {
    const project = projects.find(item => item.id === id);
    if (!project) return;
    const next = liveHome
      ? `<button type="button" class="primary-button" data-action="directory">浏览项目库${icon('arrow-right')}</button>`
      : `<button type="button" class="primary-button" data-apply="${project.id}">体验申请流程${icon('arrow-right')}</button>`;
    openDialog('项目详情 · 示例数据', `<h2 id="dialog-title">${project.title}</h2><p>${project.description}</p><div class="tag-row"><span class="tag beginner">接收新手</span><span class="tag recruit">招募中 · 示例状态</span><span class="tag">${project.club}</span></div><dl><dt>所需基础</dt><dd>${project.foundation}</dd><dt>加入后负责</dt><dd>${project.duty}</dd><dt>每周投入</dt><dd>${project.hours} 小时</dd><dt>剩余名额</dt><dd>${project.places} 人（示例业务数据）</dd><dt>截止时间</dt><dd>2026.${project.deadline}</dd></dl><h3>加入前，可以先做这些准备</h3><p>${project.prepare}</p><p>向负责人说明已有基础与可投入时间，确认任务安排后再决定加入。AI 推荐不会自动提交申请。</p><div class="dialog-actions"><button type="button" class="secondary-button" data-source="project:${project.id}">查看招募来源</button>${next}</div>`);
  }
  function showSource(id) {
    if (id === 'project' || id.startsWith('project:')) {
      const project = projects.find(item => item.id === (id.split(':')[1] || 'plant'));
      if (!project) return;
      openDialog('来源详情 · 项目招募信息', `<h2 id="dialog-title">${project.title} · 新手岗位</h2><p>这是用于演示“回答可追溯”的本地招募条目。</p><dl><dt>版本</dt><dd>v1.2</dd><dt>更新时间</dt><dd>2026.10.16</dd><dt>发布方</dt><dd>${project.club}</dd><dt>原始来源</dt><dd>同研本地原型 · 项目招募示例</dd><dt>使用范围</dt><dd>仅用于界面演示，不代表真实招募</dd></dl><h3>引用内容</h3><p>项目接收具备${project.foundation}的新手，每周投入约 ${project.hours} 小时，参与${project.duty}。</p><p>当前剩余名额、招募状态以项目详情中的业务数据为准；知识文章不作为实时名额依据。</p><div class="dialog-actions"><button type="button" class="primary-button" data-project="${project.id}">打开项目详情${icon('arrow-up-right')}</button></div>`);
    } else openDialog('来源详情 · 学长学姐经验', `<h2 id="dialog-title">从数据整理开始的 AI 项目入门</h2><dl><dt>作者</dt><dd>同研示例编辑组</dd><dt>版本 / 更新</dt><dd>v1.0 / 2026.10.15</dd><dt>原始来源</dt><dd>本地原型自编的经验条目</dd><dt>授权说明</dt><dd>演示用内容；未引用真实学长学姐投稿</dd></dl><h3>先做一件可以完成的小事</h3><p>学习标签一致性与训练集、验证集划分的概念，再读取一个图片文件夹，统计每类图片数量，并记录异常样本。</p><h3>带着问题与团队沟通</h3><p>把已有技能、每周可投入时间和练习过程中遇到的问题整理成简短说明。确认实际任务后，再有针对性地补充知识。</p><p>本文是学习建议示例，不保证录取或完成项目，也不替代具体团队的要求。</p><div class="dialog-actions"><button type="button" class="secondary-button" data-action="followup">向同研继续提问${icon('message')}</button></div>`);
  }
  function openPage(name) {
    const url = new URL(name, location.href);
    url.searchParams.set('lang', i18n.language);
    location.href = url.href;
  }
  document.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.mode) { setMode(button.dataset.mode); }
    if (button.dataset.prompt !== undefined) { input.value = i18n.text(prompts[mode][Number(button.dataset.prompt)][1]); input.focus(); }
    if (button.dataset.project) showProject(button.dataset.project);
    if (button.dataset.source) showSource(button.dataset.source);
    if (button.dataset.save) {
      const id = button.dataset.save;
      const changed=window.TongyanStore.change(s=>{s.saved=s.saved.includes(id)?s.saved.filter(v=>v!==id):[...s.saved,id];});
      if(!changed){notify('浏览器无法保存，请允许网站存储后重试。');return;}
      if(saved.has(id))saved.delete(id);else saved.add(id);
      renderProjects();
      const replacement = $(`[data-save="${id}"]`);
      if(replacement)replacement.focus({preventScroll:true});
      notify(saved.has(id) ? '已收藏，可在工作台继续查看。' : '已取消收藏。');
    }
    if (button.dataset.apply) openPage('./apply.html?project='+encodeURIComponent(button.dataset.apply));
    const action = button.dataset.action;
    if (action === 'clubs') openPage('./clubs.html');
    if (action === 'directory') openPage('./projects.html');
    if (action === 'library') {
      if (liveHome) showSource('guide');
      else openPage('./library.html');
    }
    if (action === 'followup') { dialog.close(); setMode('knowledge'); input.value = i18n.text('新手参加植物识别项目，可以从哪些任务开始？'); input.focus(); $('#ai-form').scrollIntoView({behavior:reducedMotion.matches?'instant':'smooth',block:'center'}); }
    if (action === 'explain') { setMode('projects'); input.focus(); $('#ai-form').scrollIntoView({behavior:reducedMotion.matches?'instant':'smooth',block:'center'}); }
    if (action === 'dismiss-response') $('#ai-response').hidden = true;
  });
  function answerHeader() { return `<div class="response-title"><span class="assistant-icon">${icon('sparkles')}</span><strong>同研 AI</strong><span class="sample-badge">本地示例回答</span><button type="button" class="text-button" data-action="dismiss-response" aria-label="收起回答">${icon('close')}</button></div>`; }
  function buildProjectAnswer(question) {
    const hoursMatch = question.match(/(\d+(?:\.\d+)?)\s*(?:个)?\s*(?:小时|hours?\b|hrs?\b|h\b)/i);
    if (!hoursMatch) return '<p>你每周大约能投入多少小时？补充可投入时间和已有基础后，才能判断岗位要求是否适合你。</p><p class="response-footnote">例如：我会 Python，每周能投入 6 小时，想尝试 AI 项目。</p>';
    const hours = Number(hoursMatch[1]);
    if (hours <= 0 || hours > 168) return '<p>请填写合理的每周投入时间（大于 0 且不超过 168 小时），再继续查找项目。</p>';
    const skills = [];
    if (/python/i.test(question) && !/(?:不会|不懂|没有|没学过|don't know|do not know|never learned|no experience with|no)\s*python/i.test(question)) skills.push('ai');
    if (/(?:html|css)/i.test(question) && !/(?:不会|不懂|没学过|don't know|do not know|never learned|no experience with|no)\s*(?:html|css)/i.test(question)) skills.push('web');
    if (/(?:C\s*语言|电路|\bC programming\b|\bcircuits?\b)/i.test(question) && !/(?:不会|不懂|没学过|don't know|do not know|never learned|no experience with|no)\s*(?:C\s*语言|电路|C programming|circuits?)/i.test(question)) skills.push('hardware');
    if (!skills.length) return '<p>已经了解你的时间安排。请再说说学过哪些技能，例如 Python、HTML / CSS，或 C 语言与电路基础。我会据此解释你与岗位的匹配点。</p><p class="response-footnote">本地演示按关键词匹配三个示例岗位，不是真实模型推理。</p>';
    const matched = projects.filter(project => skills.includes(project.direction) && project.hours <= hours);
    if (!matched.length) return '<p>当前示例中，没有同时满足你的基础与时间条件的岗位。可以先浏览项目要求或询问准备方向，不建议为了匹配而夸大可投入时间。</p><p class="response-footnote">结论仅覆盖本地 3 个示例项目，不代表校内没有其他机会。</p>';
    return `<p>在当前示例项目中，找到 ${matched.length} 个可以进一步了解的机会。以下理由基于你刚填写的基础与时间，请核对完整岗位要求。</p>${matched.slice(0,3).map(project=>`<div class="response-recommendation"><div><strong>${project.title}</strong><p>匹配依据：你提到的技能与岗位方向相关，每周 ${hours} 小时满足 ${project.hours} 小时的投入要求。</p><p>仍需核对：${project.foundation}。准备建议：${project.prepare}</p></div><button type="button" class="secondary-button" data-project="${project.id}">核对岗位要求${icon('arrow-up-right')}</button></div>`).join('')}<p class="response-footnote">候选结果来自本地规则演示；不提供录取承诺，也不自动提交申请。</p>`;
  }
  function buildKnowledgeAnswer(question) {
    if (!/(?:植物|Python|数据整理|plant|data preparation)/i.test(question) || /(?:Web|HTML|CSS|硬件|电路|嵌入式|hardware|circuit|embedded)/i.test(question)) return '<p>当前本地知识库只有“植物识别项目入门”示例，暂时没有足够依据回答这个问题。</p><p>可以查看已有来源，或补充更具体的项目名称和问题。正式产品应在依据不足时明确说明，不生成没有来源的结论。</p><button type="button" class="secondary-button" data-action="library">查看已有示例资料'+icon('book')+'</button>';
    return '<p><strong>可以先从数据整理开始。</strong>示例项目需要 Python 语法、列表与文件读写基础，每周投入约 6 小时。<button type="button" class="citation" data-source="project" aria-label="查看项目引用">1</button></p><p>建议先了解数据标注、训练集与验证集划分，再做“读取图片文件夹并统计数量”的小练习，把遇到的问题带给团队负责人。<button type="button" class="citation" data-source="guide" aria-label="查看经验引用">2</button></p><p class="response-footnote">项目要求与学习建议分别标明来源；实时招募名额需查看项目详情。此为本地固定示例回答。</p><div class="answer-actions"><button type="button" class="secondary-button" data-source="guide">阅读经验来源'+icon('book')+'</button><button type="button" class="text-button" data-project="plant">核对项目要求'+icon('arrow-up-right')+'</button></div>';
  }
  $('#ai-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (busy) return;
    const question = input.value.trim();
    if (!question && !liveHome) { notify('先说说你的问题，或选择一个示例提问。'); input.focus(); return; }
    if (liveHome) {
      const findingProjects = mode === 'projects';
      const search = new CustomEvent(findingProjects ? 'tongyan:find-projects' : 'tongyan:search-experience',
        { detail: question, cancelable: true });
      if (document.dispatchEvent(search)) openPage(findingProjects ? 'projects.html' : 'library.html');
      return;
    }
    busy = true;
    const selectedMode = mode;
    const button = $('#ask-button');
    button.disabled = true;
    button.setAttribute('aria-busy','true');
    const output = $('#ai-response');
    output.hidden = false;
    output.innerHTML = answerHeader()+'<p>正在整理示例项目与来源 <span class="loading-dots" aria-hidden="true"><i></i><i></i><i></i></span></p>';
    i18n.localize(output);
    output.scrollIntoView({behavior:reducedMotion.matches?'instant':'smooth',block:'center'});
    try {
      await new Promise(resolve => setTimeout(resolve, capture || reducedMotion.matches ? 20 : 520));
      output.innerHTML = answerHeader()+(selectedMode === 'projects' ? buildProjectAnswer(question) : buildKnowledgeAnswer(question));
      i18n.localize(output);
    } finally { busy=false;button.disabled=false;button.removeAttribute('aria-busy'); }
  });
  input.addEventListener('keydown', event => { if((event.ctrlKey||event.metaKey)&&event.key==='Enter'){ event.preventDefault();$('#ai-form').requestSubmit(); } });

  // Decorative, deterministic particle field. No external libraries or requests.
  const canvas = $('#particles');
  const ctx = canvas.getContext('2d');
  let width=0,height=0,particles=[],frame=0,tick=0;
  let seed=260117;
  function random(){seed=(seed*1664525+1013904223)>>>0;return seed/4294967296;}
  function fitCanvas(){
    const bounds=canvas.parentElement.getBoundingClientRect();width=bounds.width;height=bounds.height;
    const ratio=Math.min(devicePixelRatio||1,2);canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);ctx.setTransform(ratio,0,0,ratio,0,0);
    seed=260117;
    particles=Array.from({length:width<600?32:80},()=>({x:random()*width,y:random()*height,r:random()*1.5+.8,vx:(random()-.5)*.17,vy:(random()-.5)*.13,teal:random()>.5}));
    paint();
  }
  function paint(){
    ctx.clearRect(0,0,width,height);
    for(let i=0;i<particles.length;i++){
      const p=particles[i];
      // Keep text and the input field calm; visible particles frame the main content.
      const edge=p.x<width*.22||p.x>width*.78;
      const alpha=edge?.46:.11;
      for(let j=i+1;j<particles.length;j++){
        const q=particles[j],distance=Math.hypot(p.x-q.x,p.y-q.y);
        if(distance<115){ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(q.x,q.y);ctx.strokeStyle=`rgba(151,212,255,${(1-distance/115)*(edge?.42:.12)})`;ctx.lineWidth=.7;ctx.stroke();}
      }
      ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,Math.PI*2);ctx.fillStyle=p.teal?`rgba(142,244,225,${alpha})`:`rgba(173,218,255,${alpha})`;ctx.fill();
    }
  }
  function animate(time){
    frame=0;if(document.hidden||capture||reducedMotion.matches)return;
    if(time-tick>30){
      particles.forEach(p=>{p.x=(p.x+p.vx+width)%width;p.y=(p.y+p.vy+height)%height;});paint();tick=time;
    }
    frame=requestAnimationFrame(animate);
  }
  function updateMotion(){cancelAnimationFrame(frame);frame=0;paint();if(!capture&&!reducedMotion.matches&&!document.hidden)frame=requestAnimationFrame(animate);}
  new ResizeObserver(()=>{fitCanvas();updateMotion();}).observe(canvas.parentElement);
  reducedMotion.addEventListener('change',updateMotion);
  document.addEventListener('visibilitychange',updateMotion);
  i18n.init();
  if (params.has('project')) showProject(params.get('project'));
  if (params.get('ask') === 'plant') { setMode('knowledge'); input.value = i18n.text(prompts.knowledge[0][1]); input.focus(); }
  fitCanvas();updateMotion();
})();
