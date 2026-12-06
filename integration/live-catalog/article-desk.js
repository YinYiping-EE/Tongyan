import { api, beijingDate, directions, escape, linkTo, originalText, originalTextAttrs, pageLink, readId, t } from './live-ui.js'

const statusLabels = {
  draft: ['草稿', 'Draft'], in_review: ['审核中', 'In review'], published: ['已发布', 'Published'],
  returned: ['已退回', 'Returned'], superseded: ['已被新版替换', 'Superseded'],
}
const deskLink = (label, params = {}, style) => pageLink('library.html', label, { view: 'mine', ...params }, style)

export function articleSource(article) {
  const source = originalText(article.source)
  const link = /^https?:\/\//i.test(article.source_url ?? '')
    ? `<a href="${escape(article.source_url)}" target="_blank" rel="noopener noreferrer">${source}</a>`
    : source
  return `<dl class="article-provenance" style="grid-template-columns:max-content minmax(0,1fr)">
    <dt>${t('原始来源', 'Source')}</dt><dd>${link}</dd>
    <dt>${t('授权说明', 'Authorization')}</dt><dd>${originalText(article.authorization)}</dd>
  </dl>`
}

export function plainBody(text, quote = '') {
  let content = escape(text)
  if (quote) {
    const terms = quote.trim().split(/\s+/u).map((term) => term.replace(/[.*+?^$\x7b\x7d()|[\]\\]/g, '\\$&'))
    const match = new RegExp(terms.join('\\s+'), 'u').exec(text)
    if (match?.[0]) {
      const end = match.index + match[0].length
      content = `${escape(text.slice(0, match.index))}<mark data-cited-passage tabindex="-1">${escape(match[0])}</mark>${escape(text.slice(end))}`
    }
  }
  return `<div ${originalTextAttrs(text)} style="white-space:pre-wrap;overflow-wrap:anywhere">${content}</div>`
}

function versionLabel(item) {
  return `v${item.revision} · ${t(...statusLabels[item.status])}`
}

function editor(values, busy, action) {
  const direction = values.direction || ''
  const directionOptions = Object.entries(directions)
  if (direction && !Object.hasOwn(directions, direction)) directionOptions.push([direction, [direction, direction]])
  const field = (name, label, settings) =>
    `<label class="field wide">${label}<input name="${name}" value="${escape(values[name])}" ${settings}></label>`
  const area = (name, label, limit, settings = 'required') =>
    `<label class="field wide">${label}<textarea name="${name}" maxlength="${limit}" ${settings}>${escape(values[name])}</textarea></label>`
  return `<form class="work-form" method="post" data-desk-action="save">
    <fieldset ${busy ? 'disabled' : ''}>
      <div class="form-grid">
        ${field('title', t('文章标题', 'Article title'), 'required minlength="5" maxlength="80"')}
        <label class="field">${t('方向', 'Focus')}<select name="direction" required>
          <option value="">${t('选择方向', 'Choose a focus')}</option>
          ${directionOptions.map(([id, labels]) => `<option value="${escape(id)}" ${id === direction ? 'selected' : ''}>${escape(t(...labels))}</option>`).join('')}
        </select></label>
        ${field('stage', t('适用阶段', 'Stage'), 'required maxlength="100"')}
        ${area('body', t('正文（至少 100 字）', 'Article text (at least 100 characters)'), 20000, 'required minlength="100"')}
        ${area('source', t('来源', 'Source'), 2000)}
        ${field('source_url', t('来源网址（选填）', 'Source URL (optional)'), 'type="url" maxlength="2048"')}
        ${area('authorization', t('授权说明', 'Authorization'), 2000)}
      </div>
      <div class="form-actions"><button type="submit" class="primary-button">${action}</button></div>
    </fieldset>
  </form>`
}

export function createArticleDesk(params, admin) {
  const versionId = readId(params.get('version'))
  const newArticle = params.get('new') === '1'
  const revise = versionId !== null && params.get('revise') === '1'
  const page = Math.max(1, Math.min(100000, Math.floor(Number(params.get('page')) || 1)))
  let versions = []
  let current
  let hasMore = false
  let fields = {}
  let dirty = false

  async function load() {
    if (admin) {
      const queue = await api.admin.reviewQueue(page)
      versions = queue.items
      hasMore = queue.has_more
    } else if (versionId) current = await api.articles.myVersion(versionId)
    else if (!newArticle) versions = (await api.articles.mine()).items
  }

  function store(root) {
    const form = root.querySelector('form[data-desk-action="save"]')
    if (!form) return
    fields = Object.fromEntries(Array.from(form.elements).filter((item) => item.name).map((item) => [item.name, item.value]))
  }

  function update(root, form) {
    if (form?.dataset.deskAction !== 'save') return
    dirty = true
    const submit = root.querySelector('[data-submit-version]')
    if (submit) submit.disabled = true
  }

  function render(busy) {
    if (admin) {
      return `<div class="work-list">${versions.map((item) => `<section class="work-panel">
        <h2>${escape(item.title)}</h2><p class="work-note">${versionLabel(item)}</p>
        ${articleSource(item)}${plainBody(item.body)}
        <form class="work-form" method="post" data-desk-action="review" data-version="${item.id}">
          <fieldset ${busy ? 'disabled' : ''}><div class="form-grid">
            <label class="field">${t('审核决定', 'Review decision')}
              <select name="decision"><option value="publish">${t('发布', 'Publish')}</option>
                <option value="return">${t('退回修改', 'Return for revision')}</option></select></label>
            <label class="field wide">${t('审核意见', 'Review notes')}<textarea name="note" maxlength="2000" required></textarea></label>
          </div><div class="form-actions"><button type="submit" class="primary-button">${t('提交审核结果', 'Submit review')}</button></div></fieldset>
        </form>
      </section>`).join('') || `<p class="work-note">${t('当前没有待审核文章。', 'No articles are awaiting review.')}</p>`}</div>
      <div class="work-shortcuts">
        ${page > 1 ? deskLink(t('上一页', 'Previous page'), { view: 'review', page: page - 1 }) : ''}
        ${hasMore && page < 100000 ? deskLink(t('下一页', 'Next page'), { view: 'review', page: page + 1 }) : ''}
      </div>`
    }

    if (current || newArticle) {
      const canRevise = current && ['returned', 'published', 'superseded'].includes(current.status)
      const canEdit = !current || current.status === 'draft' || (canRevise && revise)
      return `<section class="work-panel">
        ${current ? `<h2>${escape(current.title)}</h2><p class="work-note">${versionLabel(current)}</p>` : ''}
        ${current?.review_note ? `<p><strong>${t('审核意见', 'Review notes')}</strong> · ${escape(current.review_note)}</p>` : ''}
        ${canEdit
          ? editor({ ...current, ...fields }, busy, revise ? t('保存修订草稿', 'Save revised draft') : t('保存草稿', 'Save draft'))
          : articleSource(current) + plainBody(current.body)}
        <div class="work-shortcuts">
          ${current?.status === 'draft' ? `<button type="button" class="secondary-button" data-submit-version ${busy || dirty ? 'disabled' : ''}>${t('提交审核', 'Submit for review')}</button>` : ''}
          ${canRevise && !revise ? deskLink(t('创建修订草稿', 'Create revised draft'), { version: current.id, revise: 1 }) : ''}
          ${deskLink(t('返回我的文章', 'Back to my articles'))}
        </div>
      </section>`
    }
    return `<div class="work-shortcuts">${deskLink(t('新建文章', 'Write an article'), { new: 1 }, 'primary-button')}</div>
      <section class="work-panel work-list">
      ${versions.map((item) => `<article class="work-row">
        <div class="row-content"><h2>${escape(item.title)}</h2><p>${versionLabel(item)} · ${beijingDate(item.updated_at)}</p></div>
        <div class="row-actions">${deskLink(t('查看版本', 'View version'), { version: item.id })}</div>
      </article>`).join('') || `<p class="work-note">${t('你还没有经验文章。', 'You have not written any articles.')}</p>`}
      </section>`
  }

  async function save(action, form) {
    if (action === 'submit') {
      if (dirty) return ''
      await api.articles.submitVersion(current.id)
      return linkTo('library.html', { view: 'mine', version: current.id })
    }
    if (action === 'review') {
      const data = new FormData(form)
      await api.admin.reviewArticle(readId(form.dataset.version), data.get('decision'), data.get('note').trim())
      return linkTo('library.html', { view: 'review', page })
    }
    const value = Object.fromEntries(Object.entries(fields).map(([key, entry]) => [key, entry.trim()]))
    value.source_url ||= null
    const result = !current ? await api.articles.create(value)
      : revise ? await api.articles.newVersion(current.article_id, value)
        : await api.articles.editVersion(current.id, value)
    return linkTo('library.html', { view: 'mine', version: result.id })
  }

  return { load, render, save, store, update }
}
