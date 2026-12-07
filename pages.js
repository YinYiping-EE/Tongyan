/* Independent club directory and experience library pages. */
(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const i18n = window.TongyanI18n;
  const page = document.body.dataset.page;
  const arrow = '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="M4 12h16m-6-6 6 6-6 6"/></svg>';
  $(`[data-nav="${page}"]`).setAttribute('aria-current', 'page');
  const href = (file, query = {}) => {
    const url = new URL(file, location.href);
    Object.entries({...query, lang:i18n.language}).forEach(([key,value])=>url.searchParams.set(key,value));
    return url.href;
  };
  const searchable = source => (source+' '+i18n.translate(source,'en')).toLocaleLowerCase();
  function renderClubs() {
    const search = $('#club-search').value.trim().toLocaleLowerCase();
    const direction = $('#club-direction').value;
    const filtered = window.TongyanData.projects.filter(project =>
      (direction==='all'||project.direction===direction) &&
      searchable([project.club,project.title,project.category,project.foundation].join(' ')).includes(search));
    $('#club-directory').innerHTML = filtered.map(project=>`<article class="directory-club" id="${project.direction}">
      <span class="article-topic">${project.category}</span><h3>${project.club.split(' · ')[0]}</h3><span class="tag">示例社团</span>
      <div class="linked-project"><span>关联项目</span><h4>${project.title}</h4><p>${project.description}</p></div>
      <dl class="club-facts"><dt>所需基础</dt><dd>${project.foundation}</dd><dt>每周投入</dt><dd>${project.hours} 小时</dd></dl>
      <a class="text-button" href="${href('./index.html',{project:project.id})}">查看项目${arrow}</a></article>`).join('');
    $('#club-empty').hidden=filtered.length>0;
    i18n.localize($('#club-directory'));
  }
  if(page==='clubs'){
    $('#club-search-form').addEventListener('submit',event=>event.preventDefault());
    $('#club-search').addEventListener('input',renderClubs);
    $('#club-direction').addEventListener('change',renderClubs);
    $('#club-reset').addEventListener('click',()=>{$('#club-search').value='';$('#club-direction').value='all';renderClubs();});
    document.addEventListener('tongyan:languagechange',renderClubs);
    renderClubs();
  }
  if(page==='library'){
    function searchLibrary(){
      const source='从数据整理开始的 AI 项目入门 同研示例编辑组 AI 项目 · 入门指南 Python 数据标注 训练集 验证集';
      const matches=searchable(source).includes($('#library-search').value.trim().toLocaleLowerCase());
      $('#library-entry').hidden=!matches;$('#library-empty').hidden=matches;
    }
    function showArticle(){
      const article=location.hash==='#ai-starter';
      $('#library-index').hidden=article;$('#ai-starter').hidden=!article;
      if(article)window.scrollTo(0,0);
    }
    $('#library-search-form').addEventListener('submit',event=>event.preventDefault());
    $('#library-search').addEventListener('input',searchLibrary);
    $('#library-reset').addEventListener('click',()=>{$('#library-search').value='';searchLibrary();});
    document.addEventListener('tongyan:languagechange',searchLibrary);
    window.addEventListener('hashchange',showArticle);
    showArticle();
  }
  i18n.init();
  if(page==='clubs'&&location.hash){
    const target=document.getElementById(location.hash.slice(1));
    if(target)requestAnimationFrame(()=>target.scrollIntoView({block:'start'}));
  }
})();
