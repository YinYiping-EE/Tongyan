import { api, directions, drawPage, escape, isUnauthorized, linkTo, pageLink, readId,
  requestError, setupPage, showMessage, signInLink, t } from './live-ui.js'

const root = document.querySelector('#work-root')
const params = new URLSearchParams(location.search)
const views = { mine: ['社团维护', 'Club maintenance'], registry: ['社团管理', 'Club administration'], invites: ['试用邀请码', 'Trial invitation codes'] }
const view = Object.hasOwn(views, params.get('view')) ? params.get('view') : 'mine'
const clubId = readId(params.get('id'))
const createClub = view === 'registry' && params.get('new') === '1'
const manageLink = (text, options = {}, style) => pageLink('manage.html', text, options, style)
const blankActivity = () => ({ name: '', link: '', description: '' })
let clubs = []
let editing
let managerDraft = ''
let inviteCode = ''
let state = 'loading'
let saving = false
let notice

function currentClub() {
  return clubs.find((club) => club.id === clubId)
}

function navigation() {
  if (!api.auth.account().is_admin) return ''
  const visible = Object.keys(views)
  return `<nav class="work-subnav" aria-label="${t('管理导航', 'Administration navigation')}">
    ${visible.map((key) => `<a href="${escape(linkTo('manage.html', { view: key }))}" ${key === view ? 'aria-current="page"' : ''}>${t(...views[key])}</a>`).join('')}
  </nav>`
}

function badge(active) {
  return `<span class="work-status ${active ? 'published' : ''}">${active ? t('启用', 'Active') : t('停用', 'Inactive')}</span>`
}

function clubList(admin) {
  const empty = admin ? t('暂时没有社团。', 'No clubs have been created.') : t('你目前没有负责维护的社团。', 'You do not manage any clubs.')
  return `${admin ? `<div class="work-shortcuts">${manageLink(t('建立社团', 'Create a club'), { view, new: 1 }, 'primary-button')}</div>` : ''}
    <section class="work-panel work-list">
      ${clubs.map((club) => `<article class="work-row">
        <div class="row-content"><h2>${escape(club.name)}</h2>${badge(club.active)}</div>
        <div class="row-actions">
          ${admin || club.active ? manageLink(admin ? t('管理权限与状态', 'Manage access and status') : t('编辑社团', 'Edit club'), { view, id: club.id }) : ''}
          ${club.active ? pageLink('clubs.html', t('查看公开页', 'View public page'), { id: club.id }, 'text-button') : ''}
        </div></article>`).join('') || `<p class="work-note">${empty}</p>`}
    </section>`
}

function clubEditor() {
  const choices = Object.entries(directions)
  if (editing.direction && !Object.hasOwn(directions, editing.direction)) choices.push([editing.direction, [editing.direction, editing.direction]])
  return `<section class="work-panel work-single">
    <h2>${createClub ? t('建立社团', 'Create a club') : t('编辑社团', 'Edit club')}</h2>
    <form method="post" class="work-form" data-form="club">
      <fieldset ${saving ? 'disabled' : ''}>
        <div class="form-grid">
          <label class="field">${t('社团名称', 'Club name')}<input name="name" minlength="2" maxlength="50" value="${escape(editing.name)}" required></label>
          <label class="field">${t('方向', 'Focus')}<select name="direction" required>
            <option value="">${t('选择方向', 'Choose a focus')}</option>
            ${choices.map(([value, labels]) => `<option value="${escape(value)}" ${editing.direction === value ? 'selected' : ''}>${escape(t(...labels))}</option>`).join('')}
          </select></label>
          <label class="field wide">${t('社团简介', 'Club description')}<textarea name="description" maxlength="2000" required>${escape(editing.description)}</textarea></label>
        </div>
        <div class="work-divider"></div>
        <h3>${t('活动与培训', 'Activities and training')}</h3>
        ${editing.activities.map((activity, index) => `<fieldset data-activity class="form-grid">
          <legend>${t(`活动 ${index + 1}`, `Activity ${index + 1}`)}</legend>
          <label class="field">${t('活动名称', 'Activity name')}<input name="activity_name" value="${escape(activity.name)}" maxlength="100" required></label>
          <label class="field">${t('活动链接', 'Activity URL')}<input type="url" name="activity_link" value="${escape(activity.link)}" maxlength="2048" required></label>
          <label class="field wide">${t('活动说明（选填）', 'Activity details (optional)')}<textarea name="activity_description" maxlength="400">${escape(activity.description)}</textarea></label>
          <button class="text-button" type="button" data-remove-activity="${index}">${t('移除此活动', 'Remove activity')}</button>
        </fieldset>`).join('')}
        <div class="form-actions">
          <button class="secondary-button" type="button" data-add-activity ${editing.activities.length >= 30 ? 'disabled' : ''}>${t('添加活动', 'Add activity')}</button>
          <button class="primary-button" type="submit">${t('保存社团', 'Save club')}</button>
          ${manageLink(t('返回列表', 'Back to list'), { view }, 'text-button')}
        </div>
      </fieldset>
    </form>
  </section>`
}

function registryDetail(club) {
  return `<section class="work-panel work-single">
    <header><h2>${escape(club.name)}</h2>${badge(club.active)}</header>
    <div class="work-shortcuts">
      <button type="button" class="secondary-button" data-club-status ${saving ? 'disabled' : ''}>${club.active ? t('停用社团', 'Disable club') : t('启用社团', 'Enable club')}</button>
      ${club.active ? pageLink('clubs.html', t('查看公开页', 'View public page'), { id: club.id }) : ''}
    </div>
    <div class="work-divider"></div>
    <h3>${t('社团维护账号', 'Club managers')}</h3>
    ${club.managers.length ? `<ul class="plain-list">${club.managers.map((username) => `<li>
      ${escape(username)} <button type="button" class="text-button" data-revoke="${escape(username)}" ${saving ? 'disabled' : ''}
        aria-label="${t('撤销维护权限', 'Revoke access')} · ${escape(username)}">${t('撤销权限', 'Revoke access')}</button>
      </li>`).join('')}</ul>` : `<p class="work-note">${t('暂未分配社团维护账号。', 'No club managers have been assigned.')}</p>`}
    <form method="post" class="work-form" data-form="manager">
      <fieldset ${saving ? 'disabled' : ''}>
        <label class="field">${t('要授权的用户名', 'Username to authorize')}<input name="username" value="${escape(managerDraft)}"
          required minlength="6" maxlength="24" pattern="[A-Za-z0-9_]{6,24}" autocapitalize="none"></label>
        <div class="form-actions"><button type="submit" class="primary-button">${t('授予维护权限', 'Grant access')}</button></div>
      </fieldset>
    </form>
  </section>${manageLink(t('返回社团管理', 'Back to club administration'), { view })}`
}

function invitePanel() {
  return `<section class="work-panel work-single">
    <p>${t('邀请码可用于注册一次。生成后可复制给试用成员。', 'Each invitation code can register one account. Copy it to share with a trial participant.')}</p>
    <div class="work-shortcuts"><button type="button" class="primary-button" data-invite ${saving ? 'disabled' : ''}>${t('生成单次邀请码', 'Generate one-time code')}</button></div>
    ${inviteCode ? `<div class="form-actions">
      <label class="field">${t('邀请码', 'Invitation code')}<input id="issued-code" readonly value="${escape(inviteCode)}"></label>
      <button type="button" class="secondary-button" data-copy>${t('复制邀请码', 'Copy invitation code')}</button>
    </div>` : ''}
  </section>`
}

function body() {
  if (state === 'loading') return `<p class="work-note" role="status">${t('正在读取…', 'Loading…')}</p>`
  if (state === 'anonymous') return signInLink()
  if (state === 'failed') return manageLink(t('重新加载', 'Reload page'), Object.fromEntries(params))
  if (state === 'forbidden') return manageLink(t('返回社团维护', 'Back to club maintenance'))
  if (view === 'invites') return navigation() + invitePanel()
  if (editing) return navigation() + clubEditor()
  if (clubId && currentClub() && view === 'registry') return navigation() + registryDetail(currentClub())
  return navigation() + clubList(view === 'registry')
}

function draw() {
  drawPage(root, t(...views[view]), body(), notice)
}

function store() {
  const club = root.querySelector('form[data-form="club"]')
  if (club) editing = {
    name: club.elements.name.value,
    direction: club.elements.direction.value,
    description: club.elements.description.value,
    activities: Array.from(club.querySelectorAll('[data-activity]'), (activity) => ({
      name: activity.elements.activity_name.value,
      link: activity.elements.activity_link.value,
      description: activity.elements.activity_description.value,
    })),
  }
  const manager = root.querySelector('form[data-form="manager"]')
  if (manager) managerDraft = manager.elements.username.value
}

async function load() {
  try {
    const account = await api.auth.restoreSession()
    if (!account) state = 'anonymous'
    else if (view !== 'mine' && !account.is_admin) {
      state = 'forbidden'
      notice = { text: t('此页面仅向平台管理员开放。', 'Only platform administrators can access this page.'), error: true }
    } else {
      if (view !== 'invites') clubs = (await (view === 'registry' ? api.admin.clubs() : api.clubs.mine())).items
      const club = currentClub()
      if (createClub) editing = { name: '', description: '', direction: '', activities: [] }
      else if (view === 'mine' && club?.active) editing = club
      else if (clubId && (!club || view === 'mine')) {
        notice = { text: t('你目前无法编辑此社团。', 'You cannot edit this club.'), error: true }
      }
      state = 'ready'
    }
  } catch (error) {
    state = isUnauthorized(error) ? 'anonymous' : 'failed'
    if (state === 'failed') notice = { text: t('暂时无法读取，请重试。', 'Could not load. Try again.'), error: true }
  } finally {
    draw()
  }
}

async function save(action, value) {
  if (saving || state !== 'ready') return
  store()
  saving = true
  notice = null
  if (action === 'invite') inviteCode = ''
  draw()
  try {
    if (action === 'club') {
      if (createClub) {
        const created = await api.admin.createClub(editing)
        location.assign(linkTo('manage.html', { view: 'registry', id: created.id }))
        return
      }
      editing = await api.clubs.edit(clubId, editing)
      notice = { text: t('社团资料已保存。', 'Club information saved.') }
    } else if (action === 'invite') {
      inviteCode = (await api.admin.issueInvite()).invite_code
      notice = { text: t('已生成单次邀请码。', 'One-time invitation code generated.') }
    } else {
      const club = currentClub()
      if (action === 'grant') {
        const name = managerDraft.trim().toLowerCase()
        await api.admin.addManager(clubId, name)
        club.managers = [...new Set([...club.managers, name])].sort()
        managerDraft = ''
        notice = { text: t('维护权限已授予。', 'Club access granted.') }
      } else if (action === 'revoke') {
        await api.admin.removeManager(clubId, value)
        club.managers = club.managers.filter((username) => username !== value)
        notice = { text: t('维护权限已撤销。', 'Club access revoked.') }
      } else {
        club.active = (await api.admin.clubStatus(clubId, !club.active)).active
        notice = { text: t('社团状态已更新。', 'Club status updated.') }
      }
    }
  } catch (error) {
    if (isUnauthorized(error)) {
      state = 'anonymous'
      clubs = []
      editing = null
      inviteCode = ''
    }
    const blocked = ['CLUB_INACTIVE', 'CLUB_MANAGER_REQUIRED'].includes(error.code)
    notice = { text: requestError(error, blocked ? t('社团已停用或维护权限已变化，请刷新。', 'The club or your access changed. Reload this page.')
      : t('操作未完成，请核对后重试。', 'Could not save. Check your entries and try again.')), error: true }
  } finally {
    saving = false
    draw()
    if (notice) root.querySelector('[data-feedback]').focus()
  }
}

async function copyCode() {
  try {
    await navigator.clipboard.writeText(inviteCode)
    showMessage(root.querySelector('[data-feedback]'), t('已复制。', 'Copied.'))
  } catch {
    const field = root.querySelector('#issued-code')
    field.focus()
    field.select()
  }
}

setupPage(root, () => { store(); draw() })
root.addEventListener('submit', (event) => {
  const form = event.target.dataset.form
  if (!form) return
  event.preventDefault()
  save(form === 'club' ? 'club' : 'grant')
})
root.addEventListener('click', (event) => {
  const button = event.target.closest('button')
  if (!button || saving) return
  if (button.hasAttribute('data-club-status')) save('status')
  if (button.hasAttribute('data-revoke')) save('revoke', button.dataset.revoke)
  if (button.hasAttribute('data-invite')) save('invite')
  if (button.hasAttribute('data-copy')) copyCode()
  if (button.hasAttribute('data-add-activity') || button.hasAttribute('data-remove-activity')) {
    store()
    const add = button.hasAttribute('data-add-activity')
    const index = add ? editing.activities.length : Number(button.dataset.removeActivity)
    if (add) editing.activities.push(blankActivity())
    else editing.activities.splice(index, 1)
    draw()
    const next = root.querySelectorAll('[data-activity]')[Math.min(index, editing.activities.length - 1)]
    if (next) next.elements.activity_name.focus()
    else root.querySelector('[data-add-activity]').focus()
  }
})
draw()
load()
