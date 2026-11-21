import { api, applicationStatus, beijingDate, drawPage, escape, isUnauthorized, pageLink, readId,
  requestError, setupPage, signInLink, t } from './live-ui.js'

const root = document.querySelector('#work-root')
const projectId = readId(new URLSearchParams(location.search).get('project'))
let team
let project
let owner = false
let loading = true
let saving = false
let notice
let applications = []
const reasons = new Map()

function applicationCard(item) {
  const basics = item.profile_snapshot
  return `<article class="work-row">
    <div class="row-content">
      <h3>${escape(basics.display_name)}</h3>
      <span class="work-status ${item.status === 'joined' ? 'joined' : ''}">${applicationStatus(item.status)}</span>
      <p>${escape(item.role_name)} · ${item.weekly_hours} ${t('小时 / 周', 'hours / week')}</p>
      <p>${t('技能', 'Skills')} · ${escape(basics.skills.join(' / '))}</p>
      ${basics.experience ? `<p>${escape(basics.experience)}</p>` : ''}
      <p>${escape(item.intent)}</p>
      ${item.reason ? `<p>${escape(item.reason)}</p>` : ''}
      ${item.status === 'awaiting_confirmation' && item.invitation_expires_at
        ? `<p>${t('邀请有效至（北京时间）', 'Invitation expires (China time)')} · ${beijingDate(item.invitation_expires_at)}</p>` : ''}
      ${item.recruitment_changed ? `<p>${t('提交申请后招募条件有更新。', 'The recruitment terms have changed.')}</p>` : ''}
    </div>
    ${item.status === 'pending_review' ? `<div class="row-actions">
      <button class="primary-button" type="button" data-invite="${item.id}" ${saving ? 'disabled' : ''}>${t('发送邀请', 'Send invitation')}</button>
      <details ${reasons.get(item.id) ? 'open' : ''}>
        <summary>${t('拒绝申请', 'Decline application')}</summary>
        <form method="post" data-reject="${item.id}">
          <fieldset ${saving ? 'disabled' : ''}><label class="field">${t('拒绝原因', 'Reason for declining')}
            <textarea name="reason" required maxlength="500">${escape(reasons.get(item.id))}</textarea></label>
            <button type="submit" class="secondary-button">${t('确认拒绝', 'Confirm decline')}</button></fieldset>
        </form>
      </details>
    </div>` : ''}
  </article>`
}

function teamBody() {
  return `<section class="work-panel">
    <header><h2>${t('团队成员', 'Team members')}</h2>
      ${owner ? pageLink('publish.html', t('管理招募', 'Manage recruitment'), { id: projectId }) : ''}</header>
    <ul class="plain-list">${team.members.map((member) => {
      const role = project.roles.find((item) => item.id === member.role_id)
      const label = role?.name ?? (member.user_id === project.owner_id ? t('负责人', 'Project owner') : t('成员', 'Member'))
      return `<li><strong>${escape(member.display_name)}</strong> · ${escape(label)}</li>`
    }).join('')}</ul>
  </section>
  ${owner ? `<section class="work-panel work-list" aria-label="${t('申请审核', 'Application review')}">
    <h2>${t('申请审核', 'Application review')}</h2>
    ${applications.map(applicationCard).join('') || `<p class="work-note">${t('暂时没有申请。', 'There are no applications yet.')}</p>`}
  </section>` : ''}`
}

function draw() {
  const title = project?.title ?? t('团队', 'Team')
  let body = `<p class="work-note" role="status">${t('正在加载团队…', 'Loading team…')}</p>`
  if (!loading) {
    if (!api.auth.account()) body = signInLink()
    else if (team) body = teamBody()
    else body = pageLink('workspace.html', t('返回工作台', 'Back to workspace'))
  }
  drawPage(root, title, body, notice)
}

function storeReasons() {
  for (const form of root.querySelectorAll('[data-reject]')) {
    reasons.set(Number(form.dataset.reject), form.elements.reason.value)
  }
}

async function load() {
  try {
    if (!await api.auth.restoreSession()) return
    const membership = (await api.teams.mine()).items.find((item) => item.project_id === projectId)
    if (!membership) {
      notice = { text: t('该团队仅向当前成员开放。', 'This team is available to its members only.'), error: true }
      return
    }
    const [currentTeam, details] = await Promise.all([api.teams.details(projectId), api.projects.details(projectId)])
    if (membership.is_owner) applications = (await api.applications.forProject(projectId)).items
    team = currentTeam
    project = details
    owner = membership.is_owner
  } catch (error) {
    if (!isUnauthorized(error)) notice = { text: t('无法加载团队，请刷新后重试。', 'Could not load the team. Reload and try again.'), error: true }
  } finally {
    loading = false
    draw()
  }
}

async function review(id, accept) {
  if (saving || !owner || !api.auth.account()) return
  storeReasons()
  saving = true
  notice = null
  draw()
  try {
    if (accept) {
      const invitation = await api.applications.invite(id)
      applications = applications.map((item) => item.id === id ? {
        ...item, status: invitation.status, invitation_id: invitation.id, invitation_expires_at: invitation.expires_at,
      } : item)
      notice = { text: t('已发送邀请。学生确认后才会加入团队。', 'Invitation sent. The student joins after accepting.') }
    } else {
      const reason = reasons.get(id)?.trim() ?? ''
      const entry = await api.applications.reject(id, reason)
      applications = applications.map((item) => item.id === id ? { ...item, status: entry.status, reason } : item)
      notice = { text: t('已拒绝申请。', 'Application declined.') }
    }
    reasons.delete(id)
  } catch (error) {
    if (isUnauthorized(error)) {
      team = null
      project = null
      applications = []
      reasons.clear()
    }
    const fallback = t('审核未完成，请刷新并核对申请状态。', 'Could not review the application. Reload and check its current status.')
    notice = { text: requestError(error, fallback), error: true }
  } finally {
    saving = false
    draw()
    root.querySelector('[data-feedback]').focus()
  }
}

setupPage(root, () => { storeReasons(); draw() })
root.addEventListener('click', (event) => {
  const invite = event.target.closest('[data-invite]')
  if (invite) review(Number(invite.dataset.invite), true)
})
root.addEventListener('submit', (event) => {
  event.preventDefault()
  review(Number(event.target.dataset.reject), false)
})
draw()
load()
