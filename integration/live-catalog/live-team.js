import { api, applicationStatus, drawPage, escape, invitationTiming, isUnauthorized, linkTo, pageLink, readId,
  requestError, setupPage, signInLink, t } from './live-ui.js'
import { createCollaboration } from './team-collaboration.js'
import { renderCoverage } from './team-coverage.js'

const root = document.querySelector('#work-root')
const params = new URLSearchParams(location.search)
const projectId = readId(params.get('project'))
const tabs = { members: ['成员与审核', 'Members and review'], tasks: ['任务看板', 'Task board'],
  resources: ['共享资料', 'Shared resources'], coverage: ['技能覆盖', 'Skill coverage'] }
const view = Object.hasOwn(tabs, params.get('view')) ? params.get('view') : 'members'
const collaboration = createCollaboration(projectId, view, params)
let team
let project
let member
let owner = false
let loading = true
let saving = false
let notice
let applications = []
let coverage
const coverageInsight = { loading: false, items: [], message: '' }
const reasons = new Map()

function applicationCard(item) {
  const basics = item.profile_snapshot
  return `<article class="work-row" id="application-${item.id}" tabindex="-1">
    <div class="row-content">
      <h3>${escape(basics.display_name)}</h3>
      <span class="work-status ${item.membership_active ? 'joined' : ''}">${applicationStatus(item.status, item.membership_active)}</span>
      <p>${escape(item.role_name)} · ${item.weekly_hours} ${t('小时 / 周', 'hours / week')}</p>
      <p>${t('技能', 'Skills')} · ${escape(basics.skills.join(' / '))}</p>
      ${basics.experience ? `<p>${escape(basics.experience)}</p>` : ''}
      <p>${escape(item.intent)}</p>
      ${item.reason ? `<p>${escape(item.reason)}</p>` : ''}
      ${item.status === 'awaiting_confirmation' && item.invitation_expires_at
        ? `<p>${invitationTiming(item.invitation_expires_at, item.confirmation_deadline)}</p>` : ''}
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
  const navigation = `<nav class="work-subnav" aria-label="${t('团队工作区', 'Team workspace')}">
    ${Object.entries(tabs).filter(([key]) => key !== 'coverage' || owner).map(([key, label]) => `<a href="${escape(linkTo('team.html', { project: projectId, view: key }))}"
      ${view === key ? 'aria-current="page"' : ''}>${t(...label)}</a>`).join('')}
  </nav>`
  if (view === 'coverage') return navigation + (owner ? renderCoverage(coverage, coverageInsight)
    : `<p class="work-note">${t('仅项目负责人可查看技能覆盖和候选组合。', 'Only the project owner can view skill coverage and candidate groups.')}</p>`)
  if (view !== 'members') return navigation + collaboration.render(team, member, owner, saving)
  const ordered = [...applications].sort((left, right) =>
    Number(right.status === 'pending_review') - Number(left.status === 'pending_review'))
  return navigation + `<section class="work-panel">
    <header><h2>${t('团队成员', 'Team members')}</h2>
      ${owner && project.status ? pageLink('publish.html', t('管理招募', 'Manage recruitment'), { id: projectId }) : ''}</header>
    <ul class="plain-list">${team.members.map((member) => {
      const role = project.roles.find((item) => item.id === member.role_id)
      const label = role?.name ?? (member.user_id === project.owner_id ? t('负责人', 'Project owner') : t('成员', 'Member'))
      return `<li><strong>${escape(member.display_name)}</strong> · ${escape(label)}
        ${member.contact ? `<span class="work-note team-contact"><strong>${t('联系方式', 'Contact')}</strong> ·
          ${escape(member.contact)}</span>` : ''}
        ${owner && member.user_id !== project.owner_id
          ? `<button class="text-button" type="button" data-remove-member="${member.id}" ${saving ? 'disabled' : ''}
            aria-label="${t('移除成员', 'Remove member')} · ${escape(member.display_name)}">${t('移除', 'Remove')}</button>` : ''}
        </li>`
    }).join('')}</ul>
    ${!owner ? `<button class="secondary-button" type="button" data-leave ${saving ? 'disabled' : ''}>${t('退出团队', 'Leave team')}</button>` : ''}
  </section>
  ${owner ? `<section class="work-panel work-list" aria-label="${t('申请审核', 'Application review')}">
    <h2>${t('申请审核', 'Application review')}</h2>
    ${ordered.map(applicationCard).join('') || `<p class="work-note">${t('暂时没有申请。', 'There are no applications yet.')}</p>`}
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
  drawPage(root, title, body, notice, { originalTitle: Boolean(project?.title) })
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
    const [currentTeam, details] = await Promise.all([api.teams.details(projectId), api.projects.details(projectId).catch((error) => {
      if (error.status !== 404) throw error
      return null
    })])
    if (view === 'members' && membership.is_owner) applications = (await api.applications.forProject(projectId)).items
    if (view === 'coverage' && membership.is_owner) coverage = await api.matching.coverage(projectId)
    await collaboration.load()
    member = currentTeam.members.find((entry) => entry.id === membership.membership_id)
    if (!member) {
      notice = { text: t('该团队仅向当前成员开放。', 'This team is available to its members only.'), error: true }
      return
    }
    team = currentTeam
    project = details ?? { title: membership.title ?? t('团队', 'Team'), roles: [],
      owner_id: team.members.find((entry) => entry.role_id === null)?.user_id }
    owner = membership.is_owner
  } catch (error) {
    if (!isUnauthorized(error)) notice = { text: t('无法加载团队，请刷新后重试。', 'Could not load the team. Reload and try again.'), error: true }
  } finally {
    loading = false
    draw()
    const applicationLink = view === 'members' && owner && /^#application-\d+$/.test(location.hash)
    const resourceLink = view === 'resources' && team && /^#resource-\d+$/.test(location.hash)
    if (applicationLink || resourceLink) {
      const linkedRecord = document.getElementById(location.hash.slice(1))
      linkedRecord?.focus({ preventScroll: true })
      linkedRecord?.scrollIntoView({ block: 'center' })
    }
  }
}

async function requestCoverageExplanation() {
  if (coverageInsight.loading || !owner || !coverage?.model_available) return
  const focusButton = () => root.querySelector('[data-explain-coverage]')
  const failure = t('暂时无法生成互补说明，可继续查看候选组合。', 'The AI explanation is unavailable. You can still review the groups.')
  coverageInsight.loading = true
  coverageInsight.message = ''
  draw()
  focusButton()?.focus({ preventScroll: true })
  try {
    const result = await api.matching.explainCoverage(projectId, AbortSignal.timeout(10000))
    coverage = result.coverage
    coverageInsight.items = result.explanations
    if (result.changed) {
      coverageInsight.message = t('团队或申请状态已更新，已刷新组合。', 'Team or application status changed. The groups have been refreshed.')
    } else if (!result.explanations.length) {
      coverageInsight.message = failure
    } else {
      coverageInsight.message = t('互补说明已更新。', 'Explanations updated.')
    }
  } catch (error) {
    coverageInsight.items = []
    if (isUnauthorized(error) || error.code === 'TEAM_NOT_FOUND' || error.code === 'OWNER_REQUIRED') {
      team = null
      project = null
    }
    coverageInsight.message = failure
  } finally {
    const focused = document.activeElement === focusButton()
    coverageInsight.loading = false
    draw()
    if (focused) {
      const target = focusButton() ?? root.querySelector('#coverage-groups')
      if (target) {
        if (!target.matches('button')) target.tabIndex = -1
        target.focus({ preventScroll: true })
      }
    }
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
        confirmation_deadline: invitation.confirmation_deadline,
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

async function updateTeam(action, data) {
  if (saving || !api.auth.account()) return
  const departure = action === 'leave' || action === 'remove'
  if (departure && !window.confirm(action === 'leave'
    ? t('退出后将失去团队访问权限。确认退出？', 'You will lose access to this team. Leave?')
    : t('移除后该成员将失去团队访问权限。确认移除？', 'This member will lose access to the team. Remove them?'))) return
  collaboration.saveDraft(root)
  saving = true
  const generating = action === 'suggest-tasks'
  const explaining = action === 'explain-risk'
  notice = generating ? { text: t('正在生成任务草稿…', 'Generating task drafts…') }
    : explaining ? { text: t('正在核对任务风险…', 'Checking task risks…') } : null
  draw()
  try {
    if (action === 'leave') {
      await api.teams.leave(projectId)
      location.assign(linkTo('workspace.html', { tab: 'applications' }))
      return
    }
    if (action === 'remove') {
      await api.teams.removeMember(projectId, data)
      team = await api.teams.details(projectId)
      notice = { text: t('已移除成员。', 'Member removed.') }
    } else {
      const next = await collaboration.submit(action, data)
      if (next) {
        location.assign(linkTo('team.html', { project: projectId, view, ...next }))
        return
      }
      notice = explaining ? null
        : { text: generating ? t('草稿已生成，请核对并勾选要保存的任务。', 'Drafts are ready. Review and select tasks to save.')
          : t('已保存。', 'Saved.') }
    }
  } catch (error) {
    if (isUnauthorized(error) || ['TEAM_NOT_FOUND', 'TASK_NOT_FOUND', 'OWNER_REQUIRED'].includes(error.code)) {
      team = null
      project = null
    }
    if (error.code === 'TASK_BATCH_UNCONFIRMED') {
      notice = null
    } else if (error.code === 'TASK_DEADLINE_PASSED') {
      notice = { text: t('任务已截止，无法更正待验收链接。请联系负责人。', 'The task deadline has passed. Contact the owner to discuss changes.'), error: true }
    } else if (error.code === 'VERSION_CONFLICT' || error.code === 'TASK_RISK_CHANGED') {
      try {
        await collaboration.load()
        notice = explaining ? { text: t('任务状态已更新，请查看进度提醒。', 'Task status changed. Check the latest task risks.') }
          : { text: t('记录已更新。请核对最新状态后再提交。', 'The record changed. Review its latest status before submitting again.'), error: true }
      } catch (refreshError) {
        if (isUnauthorized(refreshError) || refreshError.code === 'TEAM_NOT_FOUND') { team = null; project = null }
        notice = { text: t('暂时无法刷新记录，请稍后重试。', 'Could not refresh the record. Try again.'), error: true }
      }
    } else {
      const fallback = generating ? t('暂时无法生成草稿，请重试或使用批量新建。',
        'Could not generate drafts. Try again or create tasks in bulk.')
        : explaining ? t('暂时无法解读，可继续查看进度提醒或重试。', 'The AI explanation is unavailable. Check the task risks or try again.')
        : t('操作未完成，请核对输入后重试。', 'Could not save. Check your entries and try again.')
      notice = { text: requestError(error, fallback), error: true }
    }
  } finally {
    saving = false
    draw()
    const focus = notice ? root.querySelector('[data-feedback]') : root.querySelector('[data-batch-recovery], [data-task-risk-result]')
    focus?.focus()
  }
}

setupPage(root, () => { storeReasons(); collaboration.saveDraft(root); draw() })
root.addEventListener('click', (event) => {
  if (event.target.closest('[data-explain-coverage]')) requestCoverageExplanation()
  const risk = event.target.closest('[data-explain-task-risk]')
  if (risk && owner) updateTeam('explain-risk', Number(risk.dataset.explainTaskRisk))
  const invite = event.target.closest('[data-invite]')
  if (invite) review(Number(invite.dataset.invite), true)
  const remove = event.target.closest('[data-remove-member]')
  if (remove) updateTeam('remove', Number(remove.dataset.removeMember))
  if (event.target.closest('[data-leave]')) updateTeam('leave')
})
root.addEventListener('input', ({target}) => {
  if (target.matches('form[data-collab="submit"] input[name="output_url"]')) collaboration.updatePreview(target)
})
root.addEventListener('submit', (event) => {
  event.preventDefault()
  const form = event.target
  if (form.dataset.collab) updateTeam(form.dataset.collab, new FormData(form))
  else review(Number(form.dataset.reject), false)
})
root.addEventListener('change', (event) => {
  const control = event.target
  if (control.matches('form[data-collab="batch"] input[name="included"]')) {
    control.closest('section').querySelector('[data-batch-fields]').disabled = !control.checked
    control.form.querySelector('button[type="submit"]').disabled = !control.form.querySelector('input[name="included"]:checked')
  }
})
draw()
load()
