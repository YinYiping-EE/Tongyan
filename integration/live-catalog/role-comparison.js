import { api, beijingDate, escape, originalText, pageLink, projectStatus, t } from './live-ui.js'
import { skillFit } from './skill-fit.js'

const LIMIT = 3
const keyOf = ({project, role}) => project + '.' + role

function roleStatus(project, role) {
  const status = project.recruitment_status ?? project.status
  if (!role) return ['chip-off', t('岗位已失效', 'Role unavailable')]
  if (status !== 'published' && status !== 'full') return ['chip-off', projectStatus(status)]
  if (!role.is_open) return ['chip-off', t('岗位已关闭', 'Role closed')]
  if (role.remaining_capacity === 0) return ['chip-off', t('名额已满', 'No seats left')]
  return ['chip-ok', projectStatus(status)]
}

function profileFit(role, profile) {
  if (!profile) return ''
  const gap = +(role.min_hours - profile.weekly_hours).toFixed(2)
  const {missing, training} = skillFit(profile.skills, role.required_skills)
  const hours = gap > 0 ? t(`每周还差 ${gap} 小时`, `${gap} h/week short`)
    : t('每周投入达标', 'Weekly time met')
  return '<div class="role-fit"><span class="chip ' + (gap > 0 ? 'chip-warn' : 'chip-ok') + '">' + hours + '</span>' +
    (missing.length ? '<p>' + t('资料中未列出', 'Not in your profile') + ' · ' + originalText(missing.join(', ')) + '</p>' : '') +
    (training.length ? '<p>' + t('入组后培训', 'Training provided') + ' · ' + originalText(training.join(', ')) + '</p>' : '') +
    '</div>'
}

function roleFacts(project, role, differences) {
  const skills = role.required_skills.map((skill) => '<span class="chip chip-skill">' + originalText(skill) + '</span>')
  const rows = [
    [t('每周最低投入', 'Minimum weekly time'), t(role.min_hours + ' 小时', role.min_hours + ' h')],
    [t('新手条件', 'Beginner eligibility'), role.accepts_beginners ? t('接收新手', 'Beginners welcome') : t('需要一定基础', 'Prior experience required')],
    [t('所需技能', 'Required skills'), skills.length ? '<div class="chip-row">' + skills.join('') + '</div>' : t('未列出技能', 'No listed skills')],
    [t('剩余名额', 'Seats left'), escape(role.remaining_capacity)],
    [t('截止时间（北京时间）', 'Deadline (China time)'), escape(beijingDate(project.deadline))],
  ]
  return '<dl class="role-compare-facts">' + rows.map(([label, value], index) =>
    '<div' + (differences[index] ? ' class="role-difference"' : '') + '><dt>' + label +
    (differences[index] ? ' · ' + t('有差异', 'Differs') : '') + '</dt><dd>' + value + '</dd></div>').join('') + '</dl>'
}

export function createRoleComparison(root, render) {
  let profile = null
  let saved = []
  let choices = []
  let records = new Map()
  let picker = ''

  async function fetchProject(id, target = records) {
    if (!saved.some((item) => item.project_id === id && item.status !== 'unavailable')) {
      target.set(id, {})
      return
    }
    try {
      target.set(id, {data: await api.projects.details(id)})
    } catch (error) {
      target.set(id, error.status === 404 ? {} : {failed: true})
    }
  }

  function clear() {
    profile = null
    saved = []
    choices = []
    records = new Map()
    picker = ''
  }

  async function restore(favorites) {
    saved = favorites
    const value = new URLSearchParams(location.search).get('compare') ?? ''
    const keys = new Set(value.split(',').filter((key) => /^[1-9]\d{0,14}\.[1-9]\d{0,14}$/.test(key)))
    choices = [...keys].slice(0, LIMIT).map((key) => {
      const [project, role] = key.split('.').map(Number)
      return {project, role}
    }).filter(({project}) => saved.some((item) => item.project_id === project))
    const target = records
    await Promise.all([refresh(), api.profile.get().then(data => {
      if (records === target) profile = data
    }).catch(() => { /* The public comparison remains usable without a profile. */ })])
  }

  async function refresh(target = records) {
    const ids = new Set(choices.map(({project}) => project))
    if (picker) ids.add(Number(picker))
    await Promise.all([...ids].map((id) => fetchProject(id, target)))
  }

  function roleOptions() {
    const project = Number(picker)
    return records.get(project)?.data?.roles.filter((role) =>
      !choices.some((item) => item.project === project && item.role === role.id)) ?? []
  }

  function pickerHtml() {
    if (choices.length === LIMIT) return '<p class="work-note">' +
      t('移除一个岗位后可添加其他岗位。', 'Remove a role to add another one.') + '</p>'
    const available = saved.filter((item) => item.status !== 'unavailable')
    if (!available.length) return '<p class="work-note">' + t('收藏项目后就可以选择岗位。', 'Save a project to select roles.') + '</p>'
    const record = records.get(Number(picker))
    const roles = roleOptions()
    const options = available.map(({project_id, title}) => '<option value="' + project_id + '"' +
      (String(project_id) === picker ? ' selected' : '') + '>' + escape(title) + '</option>').join('')
    const detailOptions = roles.map((role) => '<option value="' + role.id + '">' + escape(role.name) + '</option>').join('')
    let message = ''
    if (picker && !record) message = t('正在读取岗位…', 'Loading roles…')
    else if (record?.failed) message = t('暂时无法读取岗位。', 'Could not load roles.') +
      ' <button type="button" class="text-button" data-compare-refresh>' + t('重试', 'Retry') + '</button>'
    else if (record && !roles.length) message = t('该项目没有其他可选岗位。', 'This project has no other roles to add.')
    return '<div class="role-compare-picker"><label class="field">' + t('收藏项目', 'Saved project') +
      '<select data-compare-project><option value="">' + t('选择项目', 'Select a project') + '</option>' + options + '</select></label>' +
      '<label class="field">' + t('岗位', 'Role') + '<select data-compare-role ' + (roles.length ? '' : 'disabled') +
      '><option value="">' + t('选择岗位', 'Select a role') + '</option>' + detailOptions + '</select></label>' +
      '<button type="button" class="secondary-button" data-compare-add disabled>' + t('加入对比', 'Add to comparison') + '</button></div>' +
      (message ? '<p class="work-note" role="status">' + message + '</p>' : '')
  }

  function card(choice, differences) {
    const record = records.get(choice.project)
    const project = record?.data
    const role = project?.roles.find(({id}) => id === choice.role)
    const projectTitle = project?.title ?? saved.find((item) => item.project_id === choice.project)?.title
    const title = role ? originalText(role.name) : (record?.failed ? t('暂时无法读取岗位', 'Role temporarily unavailable')
      : t('岗位已失效', 'Role unavailable'))
    const [tone, status] = project ? roleStatus(project, role) : ['chip-off', projectStatus('unavailable')]
    return '<article class="work-panel role-compare-card"><header><div>' +
      (projectTitle ? '<p class="work-note">' + originalText(projectTitle) + '</p>' : '') +
      '<h3>' + title + '</h3></div>' +
      (record?.failed ? '' : '<span class="chip ' + tone + '">' + status + '</span>') + '</header>' +
      (role ? profileFit(role, profile) + roleFacts(project, role, differences) : '') + '<div class="role-compare-actions">' +
      (role ? pageLink('projects.html', t('查看岗位详情', 'View role details'), choice) : '') +
      (record?.failed ? '<button type="button" class="secondary-button" data-compare-refresh>' + t('重试', 'Retry') + '</button>' : '') +
      '<button type="button" class="text-button" data-compare-remove="' + keyOf(choice) + '">' +
      t('从对比中移除', 'Remove from comparison') + '</button></div></article>'
  }

  function html() {
    const rows = choices.flatMap(choice => {
      const data = records.get(choice.project)?.data
      const role = data?.roles.find(item => item.id === choice.role)
      return role ? [[role.min_hours, role.accepts_beginners, JSON.stringify([...role.required_skills].sort()),
        role.remaining_capacity, data.deadline]] : []
    })
    const differences = rows[0]?.map((value, key) => rows.some(row => row[key] !== value)) ?? []
    return '<div class="work-shortcuts saved-project-tools">' +
      pageLink('workspace.html', t('返回我的收藏', 'Back to saved projects'), {tab: 'saved'}, 'text-button') + '</div>' +
      '<section class="work-panel role-compare-panel"><h2>' + t('岗位对比', 'Compare roles') + '</h2><p class="work-note">' +
      t('从收藏中选择 2–3 个岗位，同一个项目的不同岗位也可以比较。',
        'Choose 2–3 roles from your saved projects. You can compare different roles within the same project.') + '</p>' +
      '<div class="role-compare-summary"><p class="work-note" role="status">' +
      t('已选择 ' + choices.length + ' / 3 个岗位', choices.length + ' of 3 roles selected') + '</p>' +
      (choices.length ? '<button type="button" class="text-button" data-compare-refresh>' + t('刷新岗位信息', 'Refresh role information') + '</button>' : '') + '</div>' +
      (profile && choices.length ? '<p class="work-note">' + t('按个人资料核对', 'Compared with your profile') +
        ' · ' + t(`每周可投入 ${profile.weekly_hours} 小时`, `${profile.weekly_hours} h/week available`) + '</p>' : '') +
      pickerHtml() + '</section>' +
      (choices.length ? '<div class="role-comparison" data-count="' + choices.length + '">' + choices.map(choice => card(choice, differences)).join('') + '</div>' : '')
  }

  function update(selection) {
    choices = selection
    const address = new URL(location.href)
    address.searchParams.set('compare', choices.map(keyOf).join(','))
    history.replaceState(null, '', address)
    render()
    const next = root.querySelector('[data-compare-role]:not(:disabled)') ?? root.querySelector('[data-compare-project], [data-compare-remove]')
    next?.focus()
  }

  async function selectProject(id) {
    picker = id
    const target = records
    render()
    root.querySelector('[data-compare-project]')?.focus()
    if (id && !target.has(Number(id))) await fetchProject(Number(id), target)
    if (target !== records || picker !== id) return
    const active = root.querySelector('[data-compare-project]') === document.activeElement
    render()
    if (active) {
      const next = root.querySelector('[data-compare-role]:not(:disabled)') ?? root.querySelector('[data-compare-project]')
      next?.focus()
    }
  }

  root.addEventListener('change', ({target}) => {
    if (target.matches('[data-compare-project]')) selectProject(target.value)
    if (target.matches('[data-compare-role]')) root.querySelector('[data-compare-add]').disabled = !target.value
  })
  root.addEventListener('click', ({target}) => {
    if (target.closest('[data-compare-add]') && choices.length < LIMIT) {
      const id = Number(root.querySelector('[data-compare-role]').value)
      if (roleOptions().some((role) => role.id === id)) update([...choices, {project: Number(picker), role: id}])
    }
    const remove = target.closest('[data-compare-remove]')
    if (remove) update(choices.filter((item) => keyOf(item) !== remove.dataset.compareRemove))
    const button = target.closest('[data-compare-refresh]')
    if (button) {
      button.disabled = true
      const current = records
      refresh(current).then(() => {
        if (records !== current) return
        const active = document.activeElement === button || document.activeElement === document.body
        render()
        if (active) root.querySelector('[data-compare-refresh]')?.focus()
      })
    }
  })
  return {clear, restore, html}
}
