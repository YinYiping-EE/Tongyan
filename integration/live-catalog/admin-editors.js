import { api, escape, projectStatus, t } from './live-ui.js'

function input(label, name, value, rules = '') {
  return `<label class="field">${label}<input name="${name}" value="${escape(value)}" ${rules}></label>`
}

function textarea(label, name, value, rules = '') {
  return `<label class="field">${label}<textarea name="${name}" ${rules}>${escape(value)}</textarea></label>`
}

function check(label, name, value, attributes = '') {
  return `<label class="check-option"><input type="checkbox" name="${name}" ${value ? 'checked' : ''} ${attributes}>${label}</label>`
}

function select(label, name, value, options) {
  return `<label class="field">${label}<select name="${name}">
    ${options.map(([key, text]) => `<option value="${escape(key)}" ${value === key ? 'selected' : ''}>${escape(text)}</option>`).join('')}
  </select></label>`
}

const toLines = (items) => items?.join('\n') ?? ''
const fromLines = (value) => value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)

function quotaForm(item) {
  return `<p class="admin-edit-note">${t(
    `系统默认每天 ${item.ai_default} 次。留空使用默认值，填写 0 停用 AI。当天用量按北京时间零点重置。`,
    `The system default is ${item.ai_default} per day. Leave the limit blank to use it, or enter 0 to disable AI. Usage resets at midnight Beijing time.`)}</p>
    <div class="admin-edit-grid">
      ${input(t('每日上限', 'Daily limit'), 'daily_limit', item.ai_daily_limit, 'type="number" min="0" max="10000"')}
      ${input(t(`校正今日用量（当前 ${item.ai_used} 次）`, `Correct usage (currently ${item.ai_used})`),
        'used', '', `type="number" min="0" max="10000" placeholder="${t('留空保留当前用量', 'Blank keeps current usage')}"`)}
    </div>`
}

function accountForm(item) {
  const profile = item.profile
  const restricted = item.is_admin && api.auth.account()?.username !== item.username
  return `${input(t('登录用户名', 'Username'), 'username', item.username,
    `minlength="6" maxlength="24" pattern="[A-Za-z0-9_]{6,24}" required ${restricted ? 'readonly' : ''}`)}
  ${profile ? '' : check(t('填写个人资料', 'Add a profile'), 'include_profile', false, 'data-profile-toggle')}
  <fieldset class="admin-profile-fields" data-profile-fields ${profile ? '' : 'hidden disabled'}>
    <legend>${t('个人资料', 'Profile')}</legend>
    <div class="admin-edit-grid">
      ${input(t('显示名称', 'Display name'), 'display_name', profile?.display_name, 'maxlength="30" required')}
      ${input(t('兴趣方向', 'Interests'), 'interest', profile?.interest, 'maxlength="100" required')}
      ${input(t('每周可投入小时', 'Weekly hours'), 'weekly_hours', profile?.weekly_hours,
        'type="number" min="0.5" max="40" step="any" required')}
      ${input(t('联系方式', 'Contact information'), 'contact', profile?.contact, 'maxlength="200"')}
      ${textarea(t('技能（每行一项）', 'Skills (one per line)'), 'skills', toLines(profile?.skills), 'rows="3" required')}
      ${textarea(t('偏好岗位（每行一项）', 'Preferred roles (one per line)'), 'preferred_roles', toLines(profile?.preferred_roles), 'rows="3"')}
    </div>
    ${textarea(t('相关经验', 'Experience'), 'experience', profile?.experience, 'rows="4" maxlength="2000"')}
    ${profile?.share_contact ? `<p class="admin-edit-note">${t('修改联系方式后，用户可在工作台重新开启共享。',
      'After a contact change, the user can enable sharing again from their workspace.')}</p>` : ''}
  </fieldset>`
}

const beijingLocal = (iso) => new Date(Date.parse(iso) + 8 * 3600_000).toISOString().slice(0, 23).replace(/\.000$/, '')
const fromBeijing = (value, original) => {
  const edited = value + '+08:00'
  return Date.parse(edited) === Date.parse(original) ? original : edited
}

export function roleEditor(role = {}) {
  return `<details class="admin-role-editor" data-role ${role.id ? '' : 'open'}>
    <summary>${escape(role.name || t('新岗位', 'New role'))}</summary>
    <input type="hidden" name="role_id" value="${escape(role.id)}">
    <div class="admin-edit-grid">
      ${input(t('岗位名称', 'Role name'), 'role_name', role.name, 'minlength="2" maxlength="30" required')}
      ${input(t('名额', 'Capacity'), 'role_capacity', role.capacity ?? 1, 'type="number" min="1" max="20" required')}
      ${input(t('最低每周投入小时', 'Minimum weekly hours'), 'role_hours', role.min_hours ?? 1,
        'type="number" min="0.5" max="40" step="any" required')}
    </div>
    <div class="admin-edit-checks">
      ${check(t('开放招募', 'Open for recruitment'), 'role_open', role.is_open ?? true)}
      ${check(t('接受新手', 'Accepts beginners'), 'role_beginners', role.accepts_beginners ?? false)}
    </div>
    ${textarea(t('前置要求', 'Prerequisites'), 'role_prerequisites', role.prerequisites, 'maxlength="2000" required')}
    ${textarea(t('主要职责', 'Responsibilities'), 'role_responsibilities', role.responsibilities, 'maxlength="2000" required')}
    ${textarea(t('技能要求（每行一项）', 'Required skills (one per line)'), 'role_skills', toLines(role.required_skills))}
    ${role.id ? '' : `<button type="button" class="text-button" data-remove-role>${t('移除此新岗位', 'Remove this new role')}</button>`}
  </details>`
}

function projectForm(item) {
  const choices = item.status === 'draft' || item.status === 'ended' ? [item.status] : ['published', 'paused', 'ended']
  const clubs = [[null, t('无社团归属', 'No affiliated club')], ...item.clubs.filter((club) => club.active || club.id === item.club_id)
    .map((club) => [club.id, club.name])]
  return `<div class="admin-edit-grid">
    ${input(t('项目名称', 'Project title'), 'title', item.title, 'minlength="5" maxlength="60" required')}
    ${input(t('类别', 'Category'), 'category', item.category, 'maxlength="100" required')}
    ${input(t('方向', 'Subject area'), 'direction', item.direction, 'maxlength="100" required')}
    ${select(t('社团归属', 'Affiliated club'), 'club_id', item.club_id, clubs)}
    ${input(t('开始时间（北京时间）', 'Start (Beijing time)'), 'starts_at', beijingLocal(item.starts_at), 'type="datetime-local" step="any" required')}
    ${input(t('结束时间（北京时间）', 'End (Beijing time)'), 'ends_at', beijingLocal(item.ends_at), 'type="datetime-local" step="any" required')}
    ${input(t('招募截止（北京时间）', 'Deadline (Beijing time)'), 'deadline', beijingLocal(item.deadline), 'type="datetime-local" step="any" required')}
    ${select(t('招募状态', 'Recruitment status'), 'status', item.status, choices.map((value) => [value, projectStatus(value)]))}
    </div>
    ${textarea(t('项目简介', 'Summary'), 'summary', item.summary, 'maxlength="2000"')}
    ${textarea(t('项目目标', 'Goal'), 'goal', item.goal, 'maxlength="2000" required')}
    ${textarea(t('预期产出', 'Expected outcome'), 'expected_output', item.expected_output, 'maxlength="2000" required')}
    <h3 class="admin-edit-roles-title">${t('招募岗位', 'Recruitment roles')}</h3>
    <p class="admin-edit-note">${t('已有岗位可关闭招募。', 'To retire an existing role, close its recruitment.')}</p>
    <div data-role-list>${item.roles.map(roleEditor).join('')}</div>
    <button type="button" class="secondary-button" data-add-role ${item.roles.length >= 50 ? 'disabled' : ''}>${t('添加岗位', 'Add role')}</button>`
}

function articleForm(item, version) {
  return `<p class="admin-edit-note">${item.hidden_at
    ? t('发布修订后，文章仍保持下架。可在详情页恢复展示。', 'Publishing a revision keeps this article hidden until you restore visibility.')
    : t('发布修订后，经验库将展示新版本。', 'Publishing a revision replaces the version shown in the library.')}</p>
    ${input(t('文章标题', 'Article title'), 'title', version.title, 'minlength="5" maxlength="80" required')}
    <div class="admin-edit-grid">
      ${input(t('方向', 'Subject area'), 'direction', version.direction, 'maxlength="100" required')}
      ${input(t('阶段', 'Stage'), 'stage', version.stage, 'maxlength="100" required')}
      ${input(t('来源', 'Source'), 'source', version.source, 'maxlength="2000" required')}
      ${input(t('来源链接', 'Source URL'), 'source_url', version.source_url, 'type="url" maxlength="2048"')}
    </div>
    ${textarea(t('授权说明', 'Permission'), 'authorization', version.authorization, 'maxlength="2000" required')}
    ${textarea(t('文章正文', 'Article text'), 'body', version.body, 'rows="12" minlength="100" maxlength="20000" required')}`
}

function accountData(data, item) {
  const payload = {
    username: data.get('username').trim(), expected_username: item.username,
    profile_updated_at: item.profile?.updated_at ?? null,
  }
  if (data.has('display_name')) payload.profile = {
    display_name: data.get('display_name'), skills: fromLines(data.get('skills')), interest: data.get('interest'),
    weekly_hours: Number(data.get('weekly_hours')), preferred_roles: fromLines(data.get('preferred_roles')),
    experience: data.get('experience'), contact: data.get('contact') || null,
  }
  return payload
}

function quotaData(data, item) {
  const limit = data.get('daily_limit')
  const payload = { daily_limit: limit === '' ? null : Number(limit), expected_limit: item.ai_daily_limit }
  const used = data.get('used')
  if (used !== '') Object.assign(payload, { used: Number(used), expected_used: item.ai_used, usage_date: item.usage_date })
  return payload
}

function projectData(data, item, form) {
  const roles = [...form.querySelectorAll('[data-role]')].map((role) => {
    const value = (name) => role.querySelector(`[name="role_${name}"]`).value
    const id = value('id')
    return {
      ...(id ? { id: Number(id) } : {}),
      name: value('name'), capacity: Number(value('capacity')), min_hours: Number(value('hours')),
      accepts_beginners: role.querySelector('[name="role_beginners"]').checked,
      is_open: role.querySelector('[name="role_open"]').checked,
      prerequisites: value('prerequisites'), responsibilities: value('responsibilities'),
      required_skills: fromLines(value('skills')),
    }
  })
  return {
    title: data.get('title'), category: data.get('category'), direction: data.get('direction'),
    summary: data.get('summary').trim() || null, goal: data.get('goal'), expected_output: data.get('expected_output'),
    starts_at: fromBeijing(data.get('starts_at'), item.starts_at), ends_at: fromBeijing(data.get('ends_at'), item.ends_at),
    deadline: fromBeijing(data.get('deadline'), item.deadline), club_id: Number(data.get('club_id')) || null,
    status: data.get('status'), expected_status: item.status, draft_token: item.draft_token, revision: item.recruitment_revision,
    roles,
  }
}

function articleData(data, item, version, decision) {
  const content = Object.fromEntries(['title','direction','stage','source','source_url','authorization','body']
    .map((field) => [field, data.get(field)]))
  content.source_url ||= null
  return {
    content, decision, version_id: version.id, version_updated_at: version.updated_at,
    latest_version_id: item.latest_version_id, published_version_id: item.published_version_id,
  }
}

export const editors = {
  account: {
    label: ['编辑账号', 'Edit account'], body: accountForm,
    save: async (item, form) => {
      await api.admin.editUser(item.id, accountData(new FormData(form), item))
    },
  },
  quota: {
    label: ['调整 AI 额度', 'Adjust AI quota'], body: quotaForm,
    save: (item, form) => api.admin.editQuota(item.id, quotaData(new FormData(form), item)),
  },
  project: {
    label: ['编辑项目', 'Edit project'], body: projectForm,
    save: (item, form) => api.admin.editProject(item.id, projectData(new FormData(form), item, form)),
  },
  article: {
    label: ['编辑文章', 'Edit article'], body: articleForm,
    save: (item, form, version, decision) =>
      api.admin.editArticle(item.id, articleData(new FormData(form), item, version, decision)),
  },
}
