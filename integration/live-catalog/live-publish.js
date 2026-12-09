import { api, beijingDate, directions, drawPage, escape, isUnauthorized, linkTo, originalLanguageNote, originalText,
  originalTextAttrs, pageLink, projectCategories as categories, projectStatus, readId, recruitmentText, requestError,
  setupPage, signInLink, t } from './live-ui.js'
import { bindSkillFields, skillField, skillTags } from './skill-tags.js'
import { parseProjectOutline, projectOutlineFields, roleOutlineFields } from './project-outline.js'

const root = document.querySelector('#work-root')
const params = new URLSearchParams(location.search)
const requestedId = params.get('id')
const view = params.get('view')
const historyPage = Math.min(100000, Math.max(1, Math.floor(Number(params.get('page')) || 1)))
const eventsBefore = readId(params.get('before'))
let projectId = readId(requestedId)
let project = null
let managedClubs = []
let draft
let roles
let loading = true
let unavailable = false
let saving = false
let dirty = false
let notice
let needsLatestVersion = false
let draftChanged = false
let fieldConflicts = []
let revisions
let openRevisions
let events
let copyDates = {}
let outlineText = ''
let outlineOpen = false
let outlinePreview
let outlineAvailable = false
let outlineController
let outlineError

function blankRole() {
  return { name: '', capacity: 1, min_hours: 4, accepts_beginners: false, prerequisites: '',
    responsibilities: '', required_skills: [], is_open: true }
}

const dateFields = {
  starts_at: ['开始时间', 'Start date'],
  ends_at: ['结束时间', 'End date'],
  deadline: ['招募截止', 'Application deadline'],
}
function localTime(value) {
  return value ? new Date(Date.parse(value) + 8 * 3600000).toISOString().slice(0, 16) : ''
}

function editableFields(next) {
  return {
    title: next?.title ?? '', category: next?.category ?? '学生科研', direction: next?.direction ?? 'ai',
    club_id: next?.club_id ? String(next.club_id) : '',
    summary: next?.summary ?? '',
    goal: next?.goal ?? '', expected_output: next?.expected_output ?? '',
    ...Object.fromEntries(Object.keys(dateFields).map((key) => [key, localTime(next?.[key])])),
  }
}

function useProject(next) {
  project = next
  draft = editableFields(next)
  roles = next?.roles ?? [blankRole()]
  dirty = false
  needsLatestVersion = false
  fieldConflicts = []
  draftChanged = false
}

function select(name, label, options, value) {
  const choices = Object.entries(options)
  if (!Object.hasOwn(options, value)) choices.push([value, [value, value]])
  return `<label class="field">${label}<select name="${name}" required>
    ${choices.map(([key, text]) => `<option value="${escape(key)}" ${key === value ? 'selected' : ''}
      ${Object.hasOwn(options, key) ? '' : originalTextAttrs(key)}>
      ${escape(t(...text))}</option>`).join('')}
  </select></label>`
}

function textInput(name, label, value, attributes = '', wide = false) {
  return `<label class="field ${wide ? 'wide' : ''}">${label}
    <input name="${name}" ${attributes} ${typeof value === 'string' ? originalTextAttrs(value) : ''} value="${escape(value)}">
  </label>`
}

function textArea(name, label, value, required = true) {
  return `<label class="field wide">${label}<textarea name="${name}" ${originalTextAttrs(value)}
    maxlength="2000" ${required ? 'required' : ''}>${escape(value)}</textarea></label>`
}

function renderRole(role, index, revise) {
  const count = index + 1
  return `<fieldset class="work-panel form-grid" data-role>
    <legend>${t(`岗位 ${count}`, `Role ${count}`)}</legend>
    ${textInput('name', t('岗位名称', 'Role name'), role.name, 'required minlength="2" maxlength="30"', true)}
    ${textInput('capacity', t('招募名额', 'Places'), role.capacity, 'type="number" required min="1" max="20"')}
    ${textInput('min_hours', t('每周最低投入（小时）', 'Minimum hours per week'), role.min_hours, 'type="number" required min="0.5" max="40" step="any"')}
    <label class="check-option"><input name="accepts_beginners" type="checkbox" ${role.accepts_beginners ? 'checked' : ''}>
      ${t('接收新手', 'Beginners welcome')}</label>
    ${revise ? `<label class="check-option"><input name="is_open" type="checkbox" ${role.is_open ? 'checked' : ''}>
      ${t('继续招募此岗位', 'Keep this role open')}</label>` : ''}
    ${textArea('prerequisites', t('必要基础', 'Prerequisites'), role.prerequisites)}
    ${textArea('responsibilities', t('主要职责', 'Responsibilities'), role.responsibilities)}
    ${skillField('required_skills', t('所需技能（选填）', 'Required skills (optional)'), role.required_skills.join(', '))}
    ${roles.length > 1 && (!revise || !role.id) ? `<div class="wide"><button type="button" class="text-button" data-remove-role="${index}">
      ${t('移除此岗位', 'Remove role')}</button></div>` : ''}
  </fieldset>`
}

function stateActions() {
  if (!project) return ''
  const manage = pageLink('workspace.html', t('返回招募管理', 'Back to my projects'), { tab: 'manage' })
  let actions = ''
  if (project.status === 'draft') {
    actions = `<button class="primary-button" type="button" data-state="publish" ${dirty || saving || draftChanged ? 'disabled' : ''}>
      ${t('确认发布', 'Publish project')}</button>`
  } else {
    actions = pageLink('team.html', t('审核与团队', 'Review and team'), { project: project.id })
    actions += pageLink('publish.html', t('招募版本', 'Recruitment history'), { id: project.id, view: 'history' })
    actions += pageLink('publish.html', t('招募操作记录', 'Recruitment activity'), { id: project.id, view: 'events' })
    if (project.status !== 'ended') {
      const pause = project.status === 'published'
      actions += `<button type="button" class="secondary-button" data-state="${pause ? 'paused' : 'published'}" ${saving ? 'disabled' : ''}>
        ${pause ? t('暂停招募', 'Pause recruitment') : t('恢复招募', 'Resume recruitment')}</button>
        <button type="button" class="text-button" data-state="ended" ${saving ? 'disabled' : ''}>${t('结束招募', 'End recruitment')}</button>`
    }
  }
  actions += pageLink('publish.html', t('复制为草稿', 'Copy to draft'), { id: project.id, view: 'copy' })
  return `<div class="work-shortcuts"><span class="work-status">${projectStatus(project.status)}</span>${actions}${manage}</div>`
}

function historyView() {
  const label = (name, choices) => Object.hasOwn(choices, name) ? escape(t(...choices[name])) : originalText(name)
  const item = (title, value) => `<dt>${title}</dt><dd>${value}</dd>`
  return `<div class="work-shortcuts">${project.hidden_at
    ? pageLink('workspace.html', t('返回招募管理', 'Back to my projects'), { tab: 'manage' })
    : pageLink('publish.html', t('返回招募', 'Back to recruitment'), { id: project.id })}</div>
    ${revisions.items.map(({ revision, created_at, actor_id, terms }, index) => `<details class="work-panel" data-recruitment-revision="${revision}"
      ${(openRevisions?.has(revision) ?? (index === 0)) ? 'open' : ''}>
      <summary>${t(`版本 ${revision}`, `Version ${revision}`)} · ${beijingDate(created_at)}</summary>
      <p class="work-note">${t('操作账号编号', 'Actor ID')} · ${actor_id}</p>
      <h2>${originalText(terms.title)}</h2>
      ${originalLanguageNote(recruitmentText(terms))}
      <dl class="article-provenance" style="grid-template-columns:max-content minmax(0,1fr)">
        ${item(t('类别', 'Category'), label(terms.category, categories))}
        ${item(t('方向', 'Focus'), label(terms.direction, directions))}
        ${terms.summary ? item(t('项目简介', 'Project summary'), originalText(terms.summary)) : ''}
        ${item(t('目标', 'Goal'), originalText(terms.goal))}
        ${item(t('成果', 'Outcome'), originalText(terms.expected_output))}
        ${Object.entries(dateFields).map(([key, text]) => item(t(...text), beijingDate(terms[key]))).join('')}
        ${terms.club_id ? item(t('社团编号', 'Club ID'), terms.club_id) : ''}
      </dl>
      ${terms.roles.map((role) => `<section class="work-row">
        <div class="row-content"><h3>${originalText(role.name)}</h3>
          <p>${role.is_open ? t('招募中', 'Open') : t('已关闭', 'Closed')} · ${t(`${role.capacity} 个名额`, `${role.capacity} places`)}
            · ${t(`每周 ${role.min_hours} 小时`, `${role.min_hours} hours / week`)}
            · ${role.accepts_beginners ? t('接收新手', 'Beginners welcome') : t('需要相关经验', 'Prior experience required')}</p>
          <p>${t('所需基础', 'Prerequisites')} · ${originalText(role.prerequisites)}</p>
          <p>${t('岗位职责', 'Responsibilities')} · ${originalText(role.responsibilities)}</p>
          ${role.required_skills.length ? `<p>${t('所需技能', 'Skills')} · ${role.required_skills.map(originalText).join(' / ')}</p>` : ''}
        </div></section>`).join('')}
    </details>`).join('') || `<p class="work-note">${t('暂无已保存的招募版本。', 'No recorded recruitment versions yet.')}</p>`}
    <nav class="work-shortcuts" aria-label="${t('招募版本分页', 'Recruitment history pages')}">
      ${historyPage > 1 ? pageLink('publish.html', t('上一页', 'Previous page'), { id: project.id, view: 'history', page: historyPage - 1 }) : ''}
      ${revisions.has_more && historyPage < 100000 ? pageLink('publish.html', t('下一页', 'Next page'), { id: project.id, view: 'history', page: historyPage + 1 }) : ''}
    </nav>`
}

const recruitmentActions = {
  published: ['开放招募', 'Opened recruitment'],
  recruitment_revised: ['更新招募条件', 'Updated recruitment terms'],
  paused: ['暂停招募', 'Paused recruitment'],
  resumed: ['恢复招募', 'Resumed recruitment'],
  ended: ['结束招募', 'Ended recruitment'],
  applied: ['提交申请', 'Submitted application'],
  withdrawn: ['撤回申请', 'Withdrew application'],
  awaiting_confirmation: ['发送邀请', 'Sent invitation'],
  joined: ['确认加入', 'Confirmed membership'],
  rejected: ['拒绝', 'Declined'],
  invitation_declined: ['学生拒绝邀请', 'Student declined invitation'],
  expired: ['邀请已过期', 'Invitation expired'],
  member_left: ['成员退出', 'Member left'],
  member_removed: ['移除成员', 'Removed member'],
}

function eventsView() {
  const eventParams = { id: project.id, view: 'events' }
  const back = project.hidden_at
    ? pageLink('workspace.html', t('返回招募管理', 'Back to my projects'), { tab: 'manage' })
    : pageLink('publish.html', t('返回招募', 'Back to recruitment'), { id: project.id })
  return `<div class="work-shortcuts">${back}</div>
    <section class="work-panel"><h2>${originalText(project.title)}</h2>${originalLanguageNote(project.title)}
      ${events.items.length ? `<ol class="activity-list">${events.items.map((event) => {
        const action = Object.hasOwn(recruitmentActions, event.action) ? t(...recruitmentActions[event.action]) : event.action
        const application = event.application_id ? ` · ${t('申请编号', 'Application ID')} ${event.application_id}` : ''
        return `<li><div><strong>${escape(action)}</strong>
          <div class="work-note">${t('操作账号编号', 'Actor ID')} ${event.actor_id}${application}</div></div>
          <time datetime="${escape(event.created_at)}">${beijingDate(event.created_at)}</time>
        </li>`
      }).join('')}</ol>` : `<p class="work-note">${t('没有更多招募操作记录。', 'No recruitment activity on this page.')}</p>`}
    </section>
    <nav class="work-shortcuts" aria-label="${t('招募操作记录分页', 'Recruitment activity pages')}">
      ${eventsBefore ? pageLink('publish.html', t('最新记录', 'Most recent'), eventParams) : ''}
      ${events.next_before ? pageLink('publish.html', t('更早记录', 'Older activity'), { ...eventParams, before: events.next_before }) : ''}
    </nav>`
}

function copyView() {
  const choices = managedClubs.filter((club) => club.active)
  return `<section class="work-panel work-single"><h2>${originalText(project.title)}</h2>
    ${originalLanguageNote(project.title, choices.map((club) => club.name))}
    <p class="work-note">${t('设置新一轮时间后保存草稿。时间按北京时间填写。', 'Set the dates for the new recruitment round in China time, then save a draft.')}</p>
    <form method="post" class="work-form" data-copy-form>
      <fieldset ${saving ? 'disabled' : ''}>
        <div class="form-grid">
          ${Object.entries(dateFields).map(([name, text]) => textInput(name, t(...text), copyDates[name], 'type="datetime-local" required')).join('')}
          ${choices.length ? `<label class="field wide">${t('关联社团（选填）', 'Club affiliation (optional)')}
            <select name="club_id"><option value="">${t('不关联社团', 'No club affiliation')}</option>
              ${choices.map((club) => `<option value="${club.id}" ${originalTextAttrs(club.name)}
                ${copyDates.club_id === String(club.id) ? 'selected' : ''}>${escape(club.name)}</option>`).join('')}
            </select></label>` : ''}
        </div>
        <div class="form-actions"><button class="primary-button" type="submit">${t('复制为新草稿', 'Create copied draft')}</button>
          ${pageLink('publish.html', t('返回原招募', 'Back to original recruitment'), { id: project.id }, 'text-button')}</div>
      </fieldset>
    </form>
  </section>`
}

function canReplaceBlankRole() {
  if (roles.length !== 1) return false
  const [role] = roles
  const initial = blankRole()
  return !role.name && !role.prerequisites && !role.responsibilities && !role.required_skills.length
    && role.capacity === initial.capacity && role.min_hours === initial.min_hours && !role.accepts_beginners
}

function outlineChanges() {
  const fields = Object.entries(outlinePreview.fields).filter(([key]) => !draft[key].trim())
  const slots = canReplaceBlankRole() ? 50 : 50 - roles.length
  const roleName = (name) => name.normalize('NFKC').trim().toLowerCase()
  const newRoles = []
  const updates = new Map()
  const conflicts = []
  const ambiguous = new Set()
  for (const proposed of outlinePreview.roles) {
    const name = roleName(proposed.name)
    const matches = roles.map((role, index) => ({ role, index })).filter(({ role }) => roleName(role.name) === name)
    if (!matches.length) {
      newRoles.push(proposed)
      continue
    }
    if (matches.length > 1) {
      ambiguous.add(proposed.name)
      continue
    }
    const { role, index } = matches[0]
    const updatesForRole = updates.get(index) ?? {}
    const skipped = []
    for (const [key, value] of Object.entries(proposed)) {
      if (key === 'name') continue
      const current = key === 'required_skills' ? role.required_skills.join(', ') : role[key]
      if (String(current ?? '').trim()) {
        if (current !== value) skipped.push(key)
      } else if (!Object.hasOwn(updatesForRole, key)) {
        updatesForRole[key] = value
      }
    }
    if (Object.keys(updatesForRole).length) updates.set(index, updatesForRole)
    if (skipped.length) conflicts.push({ name: role.name, keys: skipped })
  }
  return { fields, updates, additions: newRoles.slice(0, slots), conflicts, ambiguous, limited: newRoles.length > slots }
}

function outlinePanel() {
  let preview = ''
  if (outlinePreview) {
    const { fields, updates, additions, conflicts, ambiguous, limited } = outlineChanges()
    const rows = (values, labels) => values.length ? `<dl class="article-provenance">${values.map(([key, value]) =>
      `<dt>${t(...labels[key])}</dt><dd>${escape(Object.hasOwn(dateFields, key) ? beijingDate(value + ':00+08:00') : value).replaceAll('\n', '<br>')}</dd>`).join('')}</dl>` : ''
    const roleRows = (role) => Object.keys(roleOutlineFields).filter((key) => Object.hasOwn(role, key)).map((key) => [key, role[key]])
    const changed = fields.length || updates.size || additions.length
    const schedule = { ...draft, ...Object.fromEntries(fields) }
    const conflictingDates = schedule.ends_at && (
      (schedule.starts_at && schedule.starts_at >= schedule.ends_at) || (schedule.deadline && schedule.deadline > schedule.ends_at))
    const dateConflict = Object.keys(dateFields).some((field) =>
      draft[field] && outlinePreview.fields[field] && draft[field] !== outlinePreview.fields[field])
    const missing = Object.keys(dateFields).filter((field) => !schedule[field]).map((field) => t(...dateFields[field]))
    const incompleteRoles = additions.filter((role) => !role.capacity || !role.min_hours).map((role) => escape(role.name))
    const outcomesInPreview = outlinePreview.stagesInOutcomes && fields.some(([key]) => key === 'expected_output')
    preview = `<h3>${outlinePreview.ai ? t('AI 生成的需求草稿', 'AI-generated project draft')
      : t('准备填入的内容', 'Fields ready to fill')}</h3>
      ${changed ? `${rows(fields, projectOutlineFields)}
        ${updates.size ? `<h4>${t('补齐已有岗位', 'Complete existing roles')}</h4>
          ${[...updates].map(([index, update]) => rows(roleRows({ name: roles[index].name, ...update }), roleOutlineFields)).join('')}` : ''}
        ${additions.map((role) => rows(roleRows(role), roleOutlineFields)).join('')}
        <button type="button" class="primary-button" data-use-outline>${t('填入招募表单', 'Fill recruitment form')}</button>`
      : `<p>${t('没有可填入的内容。可编辑下方表单或调整需求笔记。', 'Nothing to fill. Edit the form below or adjust the notes.')}</p>`}
      ${outlinePreview.stages?.length && !outcomesInPreview ? `<h4>${t('阶段产出建议', 'Suggested stage deliverables')}</h4>
        <ul class="plain-list">${outlinePreview.stages.map((stage) => `<li><strong>${escape(stage.title)}</strong> · ${escape(stage.deliverable)}</li>`).join('')}</ul>` : ''}
      ${outlinePreview.ai && missing.length ? `<p class="work-note">${t('请填写时间', 'Dates to enter')} · ${missing.join(t('、', ', '))}</p>` : ''}
      ${outlinePreview.ai && incompleteRoles.length ? `<p class="work-note">${t('请补齐名额或每周投入', 'Enter places or weekly hours for')}
        · ${incompleteRoles.join(t('、', ', '))}</p>` : ''}
      ${outlinePreview.skipped.length ? `<p class="work-note">${t('请核对未导入的行', 'Review lines that were not imported')} · ${outlinePreview.skipped.join(', ')}</p>` : ''}
      ${conflicts.length ? `<p class="work-note">${t('保留表单内容', 'Fields kept from the form')} · ${conflicts.map(({ name, keys }) =>
        `${escape(name)}（${keys.map((key) => t(...roleOutlineFields[key])).join(t('、', ', '))}）`).join(t('、', ', '))}</p>` : ''}
      ${ambiguous.size ? `<p class="work-note">${t('表单中有多个同名岗位，请手动核对', 'Review roles with duplicate names in the form')} · ${[...ambiguous].map(escape).join(t('、', ', '))}</p>` : ''}
      ${dateConflict ? `<p class="work-note">${t('笔记日期与表单日期有出入，填入时使用表单日期。',
        'Some dates differ. The dates already in your form will be kept.')}</p>` : ''}
      ${conflictingDates ? `<p class="work-note">${t('请调整时间：项目结束须晚于开始，招募截止不能晚于项目结束。',
        'End the project after its start. Close applications by the project end date.')}</p>` : ''}
      ${limited ? `<p class="work-note">${t('最多可保留 50 个岗位。', 'Up to 50 roles can be included.')}</p>` : ''}`
  }
  const status = outlineController ? t('正在梳理需求…', 'Preparing the draft…')
    : outlineError === 'short' ? t('请至少输入 12 个字符的需求笔记。', 'Enter at least 12 characters in the notes.')
      : outlineError ? t('AI 暂时无法生成草稿，可重试或直接整理笔记。', 'AI drafting is unavailable. Try again or preview the notes.') : ''
  return `<details class="work-panel" data-outline-panel ${outlineOpen ? 'open' : ''}>
    <summary>${t('从需求笔记整理草稿', 'Start from project notes')}</summary>
    <label class="field">${t('需求笔记', 'Project notes')}
      <textarea data-outline-input maxlength="4000" rows="4" aria-describedby="outline-help">${escape(outlineText)}</textarea>
    </label>
    <p class="work-note" id="outline-help">${t('可粘贴一段项目简介，或逐行写“项目目标：…”“预期成果：…”。每个岗位以“岗位：…”开头，随后写名额、每周投入和职责。日期使用北京时间 YYYY-MM-DD HH:mm。已填字段会保留。',
    'Paste a summary or use labeled lines such as “Project goal: …” and “Expected outcome: …”. Start each role with “Role: …”, then add places, weekly hours and responsibilities. Use China time in YYYY-MM-DD HH:mm format. Existing fields are kept.')}</p>
    <div class="work-shortcuts">
      <button type="button" class="secondary-button" data-preview-outline>${t('整理并预览', 'Preview notes')}</button>
      ${outlineAvailable ? `<button type="button" class="secondary-button" data-ai-outline
        aria-disabled="${Boolean(outlineController)}">${t('用 AI 梳理需求', 'Draft with AI')}</button>` : ''}
    </div>
    <div data-outline-preview aria-live="polite">${status ? `<p class="work-note">${status}</p>` : ''}${preview}</div>
  </details>`
}

function mergeAiOutline(local, generated, notes) {
  const authored = { ...local.fields }
  if (Object.keys(authored).length === 1 && authored.summary === notes.trim() && generated.fields.summary) {
    delete authored.summary
  }
  const fields = { ...generated.fields, ...authored }
  let stagesInOutcomes = false
  if (generated.stages.length) {
    const outcomes = generated.stages.map(({ title, deliverable }) => `${title} · ${deliverable}`).join('\n')
    const combined = [fields.expected_output, outcomes].filter(Boolean).join('\n')
    if (combined.length <= 2000) {
      fields.expected_output = combined
      stagesInOutcomes = true
    }
  }
  const generatedRoles = generated.roles.map(({ required_skills, ...role }) => ({
    ...role, ...(required_skills?.length ? { required_skills: required_skills.join(', ') } : {}),
  }))
  const byName = new Map(generatedRoles.map((role) => [role.name, role]))
  const suggestedRoles = local.roles.length
    ? local.roles.map((role) => ({ ...byName.get(role.name), ...role }))
    : generatedRoles
  return { ...local, fields, roles: suggestedRoles, stages: generated.stages, stagesInOutcomes, ai: true }
}

function cancelOutlineRequest() {
  outlineController?.abort()
  outlineController = undefined
  outlineError = undefined
}

async function generateOutline() {
  if (outlineController) return
  storeDraft()
  const notes = outlineText.trim()
  if (notes.length < 12) {
    outlineError = 'short'
    draw()
    root.querySelector('[data-outline-input]').focus()
    return
  }
  const local = parseProjectOutline(notes)
  const declared = local.roles.length ? local.roles : roles
  const names = [...new Set(declared.map(({ name }) => name.trim()).filter(Boolean))]
  const controller = new AbortController()
  outlineController = controller
  outlineError = undefined
  outlinePreview = undefined
  draw()
  root.querySelector('[data-ai-outline]').focus({ preventScroll: true })
  const timeout = setTimeout(() => controller.abort(), 10000)
  try {
    const generated = await api.projects.generateOutline(notes, names.slice(0, 8), controller.signal)
    if (outlineController === controller) outlinePreview = mergeAiOutline(local, generated, notes)
  } catch {
    if (outlineController === controller) outlineError = 'unavailable'
  } finally {
    clearTimeout(timeout)
    if (outlineController === controller) {
      const focused = document.activeElement?.matches('[data-ai-outline]')
      storeDraft()
      outlineController = undefined
      draw()
      if (focused) (root.querySelector('[data-use-outline]') ?? root.querySelector('[data-ai-outline]'))?.focus({ preventScroll: true })
    }
  }
}

const projectFieldLabels = { ...projectOutlineFields, category: ['项目类别', 'Category'],
  direction: ['项目方向', 'Project focus'], club_id: ['关联社团', 'Club affiliation'] }
const roleFieldLabels = { ...roleOutlineFields, name: ['岗位名称', 'Role name'],
  accepts_beginners: ['接收新手', 'Beginners welcome'], is_open: ['继续招募', 'Keep open'] }

function displayConflictValue(field, value) {
  if (typeof value === 'boolean') return value ? t('是', 'Yes') : t('否', 'No')
  if (field === 'direction' && Object.hasOwn(directions, value)) return t(...directions[value])
  if (field === 'category' && Object.hasOwn(categories, value)) return t(...categories[value])
  if (field === 'club_id' && value) return managedClubs.find((club) => String(club.id) === value)?.name ?? `#${value}`
  return (Array.isArray(value) ? value.join(' / ') : value) || t('未填写', 'Empty')
}

function recruitmentConflictPanel() {
  if (draftChanged) return `<section class="work-panel">
    <a class="secondary-button" href="${escape(linkTo('publish.html', { id: projectId }))}" target="_blank" rel="noopener">
      ${t('在新标签页核对最新草稿', 'Review the latest draft in a new tab')}
    </a></section>`
  if (needsLatestVersion) return `<section class="work-panel">
    <button type="button" class="primary-button" data-latest-recruitment ${saving ? 'disabled' : ''}>
      ${saving ? t('正在读取最新版…', 'Loading the latest version…') : t('对照最新版本', 'Compare with latest version')}
    </button></section>`
  if (!fieldConflicts.length) return ''
  return `<section class="work-panel work-list" aria-label="${t('核对招募修改', 'Review recruitment changes')}">
    <h2>${t('核对招募修改', 'Review recruitment changes')}</h2>
    <p class="work-note">${t('这些字段在两个会话中都修改过，请选择保留的内容。', 'Choose which value to keep for each field edited in both sessions.')}</p>
    ${fieldConflicts.map(({ roleName, field, remote, local }, index) => {
      const labels = roleName ? roleFieldLabels : projectFieldLabels
      return `<article class="work-row"><div class="row-content">
        <h3>${roleName ? escape(roleName) + ' · ' : ''}${t(...labels[field])}</h3>
        <p><strong>${t('最新版本', 'Latest version')}</strong> · ${escape(displayConflictValue(field, remote))}</p>
        <p><strong>${t('我的修改', 'My edit')}</strong> · ${escape(displayConflictValue(field, local))}</p>
      </div><div class="row-actions">
        <button type="button" class="secondary-button" data-recruitment-resolution="latest" data-conflict-index="${index}">${t('用最新版', 'Keep latest')}</button>
        <button type="button" class="secondary-button" data-recruitment-resolution="local" data-conflict-index="${index}">${t('用我的修改', 'Keep my edit')}</button>
      </div></article>`
    }).join('')}
  </section>`
}

function projectForm() {
  if (project?.status === 'ended') return stateActions()
  const revision = project && project.status !== 'draft'
  const current = project?.club_id
  const choices = managedClubs.filter((club) => club.active)
  const recorded = current && !choices.some((club) => club.id === current)
    ? [{ id: current, name: t(`现有归属 #${current}`, `Current affiliation #${current}`) }] : []
  const clubOptions = [...choices, ...recorded]
  const languageNote = originalLanguageNote(recruitmentText(draft, roles), choices.map((club) => club.name))
  return `${project ? recruitmentConflictPanel() : outlinePanel()}<form method="post" class="work-form" data-project-form>
    <fieldset ${saving || fieldConflicts.length ? 'disabled' : ''}>
      <section class="work-panel form-grid" data-project-fields>
        ${languageNote ? `<div class="wide">${languageNote}</div>` : ''}
        ${textInput('title', t('项目名称', 'Project name'), draft.title, 'required minlength="5" maxlength="60"', true)}
        ${select('category', t('项目类别', 'Category'), categories, draft.category)}
        ${select('direction', t('项目方向', 'Project focus'), directions, draft.direction)}
        ${clubOptions.length ? `<label class="field wide">${t('关联社团（选填）', 'Club affiliation (optional)')}
          <select name="club_id"><option value="">${t('不关联社团', 'No club affiliation')}</option>
          ${clubOptions.map((club) => `<option value="${club.id}" ${originalTextAttrs(club.name)}
            ${draft.club_id === String(club.id) ? 'selected' : ''}>${escape(club.name)}</option>`).join('')}
          </select></label>` : ''}
        ${textArea('summary', t('项目简介', 'Project summary'), draft.summary, !project)}
        ${textArea('goal', t('项目目标', 'Project goal'), draft.goal)}
        ${textArea('expected_output', t('预期成果', 'Expected outcome'), draft.expected_output)}
        <h2 class="wide">${t('时间安排（北京时间）', 'Schedule (China time)')}</h2>
        ${Object.entries(dateFields).map(([name, label]) => textInput(name, t(...label), draft[name], 'type="datetime-local" required')).join('')}
      </section>
      <h2>${t('招募岗位', 'Recruiting roles')}</h2>
      ${roles.map((role, index) => renderRole(role, index, revision)).join('')}
      <div class="work-shortcuts">
        <button type="button" class="secondary-button" data-add-role ${roles.length >= 50 ? 'disabled' : ''}>${t('添加岗位', 'Add role')}</button>
        <button type="submit" class="primary-button" ${needsLatestVersion || draftChanged || roles.length > 50 ? 'disabled' : ''}>
          ${revision ? t('保存招募条件', 'Save recruitment changes') : t('保存草稿', 'Save draft')}</button>
      </div>
      ${roles.length > 50 ? `<p class="work-note">${t('最多保留 50 个岗位，请移除多余的新增岗位。', 'Keep up to 50 roles. Remove extra roles added in this session.')}</p>` : ''}
    </fieldset>
  </form>${stateActions()}`
}

function storeDraft() {
  const shown = root.querySelectorAll('[data-recruitment-revision]')
  if (shown.length) {
    openRevisions = new Set(Array.from(shown).filter((entry) => entry.open).map((entry) => Number(entry.dataset.recruitmentRevision)))
  }
  const panel = root.querySelector('[data-outline-panel]')
  if (panel) {
    outlineOpen = panel.open
    outlineText = panel.querySelector('[data-outline-input]').value
  }
  const copy = root.querySelector('[data-copy-form]')
  if (copy) copyDates = Object.fromEntries(
    Array.from(copy.elements).filter((input) => input.name).map((input) => [input.name, input.value]),
  )
  const fields = root.querySelector('[data-project-fields]')
  if (!fields) return
  for (const input of fields.querySelectorAll('[name]')) draft[input.name] = input.value
  roles = Array.from(root.querySelectorAll('[data-role]'), (group, index) => {
    const value = (name) => group.querySelector(`[name="${name}"]`).value
    const number = (name) => value(name) === '' ? '' : Number(value(name))
    const flag = (name) => group.querySelector(`[name="${name}"]`)?.checked
    const original = roles[index]
    const tags = value('required_skills')
    return {
      ...original, name: value('name'), capacity: number('capacity'), min_hours: number('min_hours'),
      accepts_beginners: flag('accepts_beginners'), is_open: flag('is_open') ?? original.is_open,
      prerequisites: value('prerequisites'), responsibilities: value('responsibilities'),
      required_skills: skillTags(tags, original.required_skills),
    }
  })
}

function draw() {
  const title = view === 'history' ? t('招募版本', 'Recruitment history')
    : view === 'events' ? t('招募操作记录', 'Recruitment activity')
    : view === 'copy' ? t('复制招募草稿', 'Copy recruitment draft')
      : project && project.status !== 'draft' ? t('管理招募', 'Manage recruitment') : t('发布招募', 'Create a project')
  let body = `<p class="work-note" role="status">${t('正在加载…', 'Loading…')}</p>`
  if (!loading) {
    if (unavailable) body = pageLink('workspace.html', t('返回招募管理', 'Back to my projects'), { tab: 'manage' })
    else if (!api.auth.account()) body = signInLink()
    else if (view === 'history') body = historyView()
    else if (view === 'events') body = eventsView()
    else if (view === 'copy') body = copyView()
    else body = projectForm()
  }
  drawPage(root, title, body, notice)
}

async function load() {
  try {
    if (!await api.auth.restoreSession()) return
    const viewingRecords = view === 'history' || view === 'events'
    const fresh = requestedId === null && !viewingRecords && view !== 'copy'
    const [clubs, capability] = await Promise.all([
      api.clubs.mine(),
      fresh ? api.projects.outlineAvailable().catch(() => ({ available: false })) : { available: false },
    ])
    managedClubs = clubs.items
    outlineAvailable = capability.available
    if (requestedId !== null || viewingRecords || view === 'copy') {
      const own = (await api.projects.mine()).find((item) => item.id === projectId && (viewingRecords || !item.hidden_at))
      unavailable = !own
      if (unavailable) notice = { text: t('该项目不可编辑。', 'This project is not available to edit.'), error: true }
      if (own) {
        useProject(own)
        if (view === 'history') revisions = await api.projects.history(own.id, historyPage)
        if (view === 'events') events = await api.projects.recruitmentEvents(own.id, eventsBefore ?? undefined)
        if (view === 'copy' && managedClubs.some((club) => club.active && club.id === own.club_id)) copyDates.club_id = String(own.club_id)
      }
    }
  } catch (error) {
    unavailable = !isUnauthorized(error)
    if (unavailable) notice = { text: t('加载失败，请稍后重试。', 'Could not load the project. Try again.'), error: true }
  } finally {
    loading = false
    draw()
  }
}

function payload() {
  const revised = project && project.status !== 'draft'
  return {
    ...draft,
    ...Object.fromEntries(Object.keys(dateFields).map((key) => [key,
      localTime(project?.[key]) === draft[key] ? project[key] : draft[key] + ':00+08:00'])),
    club_id: draft.club_id ? Number(draft.club_id) : null,
    ...(revised ? { revision: project.recruitment_revision } : {}),
    roles: roles.map(({ id, is_open, name, capacity, min_hours, accepts_beginners, prerequisites, responsibilities, required_skills }) => ({
      name, capacity, min_hours, accepts_beginners, prerequisites, responsibilities, required_skills,
      ...(revised ? { id, is_open } : {}),
    })),
  }
}

function mergeRecruitmentFields(original, local, latest, labels, role) {
  const merged = { ...latest }
  const same = (left, right) => JSON.stringify(left) === JSON.stringify(right)
  for (const field of Object.keys(labels)) {
    if (same(original[field], local[field]) || same(latest[field], local[field])) continue
    if (same(original[field], latest[field])) merged[field] = local[field]
    else fieldConflicts.push({ roleId: role?.id, roleName: role?.name, field, remote: latest[field], local: local[field] })
  }
  return merged
}

async function reviewLatestRecruitment() {
  storeDraft()
  saving = true
  notice = null
  draw()
  try {
    const latest = (await api.projects.mine()).find((item) => item.id === projectId && !item.hidden_at)
    if (!latest || !['published', 'paused'].includes(latest.status)) {
      notice = { text: t('该项目当前无法修改招募条件。', 'Recruitment terms can no longer be edited.'), error: true }
      return
    }
    const originalRoles = new Map(project.roles.map((role) => [role.id, role]))
    const localRoles = new Map(roles.filter((role) => role.id).map((role) => [role.id, role]))
    draft = mergeRecruitmentFields(editableFields(project), draft, editableFields(latest), projectFieldLabels)
    roles = latest.roles.map((role) => originalRoles.has(role.id) && localRoles.has(role.id)
      ? mergeRecruitmentFields(originalRoles.get(role.id), localRoles.get(role.id), role, roleFieldLabels, role) : role)
      .concat(roles.filter((role) => !role.id))
    project = latest
    needsLatestVersion = false
    notice = { text: fieldConflicts.length ? t('已载入最新版，保留了可合并的修改。请核对冲突字段。',
      'The latest version and compatible edits are loaded. Review conflicting fields.')
      : t('已载入最新版并保留你的修改。请核对后保存。', 'The latest version and your edits are loaded. Review before saving.') }
  } catch {
    notice = { text: t('无法读取最新招募条件，请重新对照。', 'Could not load the latest recruitment terms. Try again.'), error: true }
  } finally {
    saving = false
    draw()
    root.querySelector('[data-feedback]').focus()
  }
}

async function change(state) {
  if (saving || !api.auth.account() || (state === 'publish' && dirty)) return
  if (draftChanged && (!state || state === 'publish')) return
  if (!state && (needsLatestVersion || fieldConflicts.length || roles.length > 50)) return
  if (state === 'ended' && !window.confirm(t('结束后无法恢复招募。确定结束？', 'Recruitment cannot resume after it ends. Continue?'))) return
  storeDraft()
  cancelOutlineRequest()
  saving = true
  notice = null
  draw()
  try {
    if (state === 'copy') {
      const dates = Object.fromEntries(Object.keys(dateFields).map((name) => [name, copyDates[name] + ':00+08:00']))
      const created = await api.projects.copy(project.id, { ...dates, club_id: copyDates.club_id ? Number(copyDates.club_id) : null })
      location.assign(linkTo('publish.html', { id: created.id }))
      return
    }
    if (!state) {
      const input = payload()
      const next = !project ? await api.projects.create(input)
        : project.status === 'draft' ? await api.projects.editDraft(project.id, input, project.draft_token)
          : await api.projects.revise(project.id, input)
      useProject(next)
      projectId = next.id
      const address = new URL(location.href)
      address.searchParams.set('id', projectId)
      history.replaceState(null, '', address)
      notice = { text: next.status === 'draft' ? t('已保存草稿。核对后可确认发布。', 'Draft saved. Review it before publishing.')
        : t('已保存招募条件。', 'Recruitment changes saved.') }
    } else {
      const result = state === 'publish' ? await api.projects.publish(project.id, project.draft_token)
        : await api.projects.status(project.id, state)
      project = { ...project, status: result.status }
      notice = { text: state === 'publish' ? t('项目已发布。', 'Project published.')
        : t('招募状态已更新。', 'Recruitment status updated.') }
    }
  } catch (error) {
    if (error.code === 'DRAFT_CHANGED') {
      draftChanged = true
      notice = { text: t('草稿已由其他会话更新。当前标签页保留你的内容，请核对最新草稿后操作。',
        'Another session updated the draft. Your entries remain in this tab. Review the latest draft before continuing.'), error: true }
      return
    }
    if (error.code === 'RECRUITMENT_REVISION_CONFLICT') {
      needsLatestVersion = true
      notice = { text: t('其他会话已保存新版招募条件。请对照最新版后保存你的修改。',
        'Another session saved newer recruitment terms. Compare with the latest version before saving your edits.'), error: true }
      return
    }
    const fallback = state === 'copy' ? t('复制失败，请检查所选社团和新一轮日期。', 'Could not copy. Check the club affiliation and new recruitment dates.')
        : t('保存失败，请检查项目和岗位设置后重试。', 'Could not save. Check the project and role details.')
    notice = { text: requestError(error, fallback), error: true }
  } finally {
    saving = false
    draw()
    root.querySelector('[data-feedback]').focus()
  }
}

useProject(null)
bindSkillFields(root)
setupPage(root, () => { storeDraft(); draw() })
root.addEventListener('input', (event) => {
  if (event.target.hasAttribute('data-outline-input')) {
    cancelOutlineRequest()
    outlinePreview = null
    root.querySelector('[data-ai-outline]')?.setAttribute('aria-disabled', 'false')
    root.querySelector('[data-outline-preview]').replaceChildren()
    return
  }
  dirty = true
  const publish = root.querySelector('[data-state="publish"]')
  if (publish) publish.disabled = true
})
root.addEventListener('submit', (event) => {
  event.preventDefault()
  change(event.target.hasAttribute('data-copy-form') ? 'copy' : undefined)
})
root.addEventListener('click', (event) => {
  const button = event.target.closest('button')
  if (!button || saving) return
  if (button.hasAttribute('data-latest-recruitment')) {
    reviewLatestRecruitment()
  } else if (button.dataset.recruitmentResolution) {
    const [resolved] = fieldConflicts.splice(Number(button.dataset.conflictIndex), 1)
    const target = resolved.roleId ? roles.find((role) => role.id === resolved.roleId) : draft
    if (button.dataset.recruitmentResolution === 'local') target[resolved.field] = resolved.local
    if (!fieldConflicts.length) notice = { text: t('已选定冲突字段。请核对表单后保存。',
      'Conflicting fields are resolved. Review the form before saving.') }
    draw()
    const next = root.querySelector('[data-recruitment-resolution]') ?? root.querySelector('[data-feedback]')
    next.focus()
  } else if (button.hasAttribute('data-ai-outline') && !project) {
    generateOutline()
  } else if (button.hasAttribute('data-preview-outline') && !project) {
    cancelOutlineRequest()
    storeDraft()
    outlinePreview = parseProjectOutline(outlineText)
    draw()
    root.querySelector('[data-preview-outline]').focus()
  } else if (button.hasAttribute('data-use-outline') && !project && outlinePreview) {
    storeDraft()
    const { fields, updates, additions } = outlineChanges()
    Object.assign(draft, Object.fromEntries(fields))
    for (const [index, update] of updates) {
      const { required_skills, ...values } = update
      Object.assign(roles[index], values)
      if (required_skills) roles[index].required_skills = skillTags(required_skills)
    }
    if (additions.length) {
      if (canReplaceBlankRole()) roles = []
      roles.push(...additions.map((role) => ({
        ...blankRole(), capacity: '', min_hours: '', ...role, required_skills: skillTags(role.required_skills ?? ''),
      })))
    }
    outlinePreview = null
    outlineOpen = false
    dirty = true
    notice = { text: t('已填入表单。请核对并补齐招募条件后保存草稿。', 'Draft fields filled. Review and complete the form before saving.') }
    draw()
    root.querySelector('[data-project-fields] [name="title"]').focus()
  } else if (button.dataset.state) {
    change(button.dataset.state)
  } else if (button.hasAttribute('data-add-role') || button.hasAttribute('data-remove-role')) {
    storeDraft()
    if (button.hasAttribute('data-add-role')) roles.push(blankRole())
    else roles.splice(Number(button.dataset.removeRole), 1)
    dirty = true
    draw()
    const items = root.querySelectorAll('[data-role]')
    const index = button.hasAttribute('data-add-role') ? items.length - 1 : Math.min(items.length - 1, Number(button.dataset.removeRole))
    items[index]?.querySelector('[name="name"]').focus()
  }
})
draw()
load()
