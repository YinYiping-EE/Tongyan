import { applicationStatus, escape, linkTo, originalLanguageNote, originalText, t } from './live-ui.js'

const skills = (values) => values.map(originalText).join(' / ') || t('无', 'None')

function applicationLink(projectId, item) {
  const name = item.display_name ?? t(`申请 #${item.application_id}`, `Application #${item.application_id}`)
  const address = linkTo('team.html', { project: projectId }) + '#application-' + item.application_id
  return `<a href="${escape(address)}">${originalText(name)}</a>`
}

function renderExplanation(explanation, group, projectId, roles) {
  if (!explanation) return ''
  const byId = new Map(group.candidates.map((item) => [item.application_id, item]))
  return `<div class="work-divider"></div>
    <h4>${t('AI 互补说明', 'AI explanation')}</h4>
    <ul class="plain-list">${explanation.highlights.map((item) => `<li>
      ${applicationLink(projectId, byId.get(item.application_id))} · <strong>${originalText(item.skill)}</strong>
      · ${item.unique_to_candidate ? t('该组合中仅此人申报', 'Reported only by this applicant in the group')
        : t('与其他候选人共有', 'Shared with other candidates')}
      <p class="work-note">${item.check === 'sample' ? t('可查看相关作品或练习。', 'Review a related work sample.')
        : t('可询问相关实践经历。', 'Ask about relevant experience.')}</p></li>`).join('')}</ul>
    ${explanation.next_gap ? `<p><strong>${t('建议优先补充', 'Priority skill gap')}</strong> · ${originalText(explanation.next_gap)}
      ${explanation.role_ids.length ? `· ${t('有余量的相关岗位', 'Related roles with room')} ·
        ${explanation.role_ids.map((id) => originalText(roles.get(id))).join(' / ')}` : ''}</p>` : ''}`
}

export function renderCoverage(result, insight) {
  const roles = new Map(result.roles.map((role) => [role.id, role.name]))
  const missing = new Set(result.missing_skills)
  const explanations = new Map(insight.items.map((item) => [item.group_index, item]))
  return `<section class="work-panel">
    <h2>${t('团队技能覆盖', 'Team skill coverage')}</h2>
    ${originalLanguageNote(result.required_skills, result.covered_skills, result.missing_skills,
      result.members.map(({ display_name, skills }) => [display_name, skills]),
      result.roles.map(({ name, required_skills }) => [name, required_skills]))}
    <p class="work-note">${t('招募版本', 'Recruitment version')} ${result.recruitment_revision}</p>
    <p><strong>${t('项目所需技能', 'Required skills')}</strong> · ${skills(result.required_skills)}</p>
    <p><strong>${t('已覆盖技能', 'Covered skills')}</strong> · ${skills(result.covered_skills)}</p>
    <p><strong>${t('当前缺口', 'Current gaps')}</strong> · ${skills(result.missing_skills)}</p>
    <div class="work-divider"></div>
    <h3>${t('成员自述技能', 'Members’ reported skills')}</h3>
    <ul class="plain-list">${result.members.map((item) => `<li><strong>${originalText(item.display_name)}</strong> · ${skills(item.skills)}</li>`).join('')}</ul>
    <h3>${t('岗位余量', 'Role availability')}</h3>
    <ul class="plain-list">${result.roles.map((role) => {
      const gaps = role.required_skills.filter((skill) => missing.has(skill.trim().toLowerCase()))
      return `<li><strong>${originalText(role.name)}</strong> ·
        ${role.is_open ? t(`剩余 ${role.remaining_capacity} 个名额`, `${role.remaining_capacity} places left`) : t('岗位已关闭', 'Role closed')}
        · ${t(`每周最低 ${role.min_hours} 小时`, `From ${role.min_hours} hours per week`)}
        · ${skills(role.required_skills)}
        ${gaps.length ? `<p class="work-note">${t('可通过此岗位补充的技能', 'Skills this role could fill')} · ${skills(gaps)}</p>` : ''}
      </li>`
    }).join('')}</ul>
  </section>
  <section aria-labelledby="coverage-groups">
    <h2 id="coverage-groups">${t('候选组合', 'Candidate groups')}</h2>
    ${result.model_available ? `<div class="work-shortcuts"><button type="button" class="secondary-button" data-explain-coverage
      aria-disabled="${insight.loading}">${insight.loading ? t('正在分析组合…', 'Analyzing groups…')
        : explanations.size ? t('重新生成互补说明', 'Regenerate explanations') : t('生成互补说明', 'Explain candidate groups')}</button></div>` : ''}
    ${insight.message ? `<p class="work-note" role="status">${insight.message}</p>` : ''}
    ${result.search_limited ? `<p class="work-note">${t('部分搭配尚未检查，可继续在申请审核中比较候选人。', 'Some combinations remain unchecked. You can compare the applicants in the review panel.')}</p>` : ''}
    ${result.candidates_without_skills ? `<p class="work-note">${t(
      `${result.candidates_without_skills} 名申请者未提供技能标签，可在申请审核时联系补充。`,
      `${result.candidates_without_skills} applicant(s) have no skill tags. Ask for details during application review.`,
    )}</p>` : ''}
    ${result.groups.length ? result.groups.map((group, index) => `<article class="work-panel">
      <header><h3>${t(`组合 ${index + 1}`, `Group ${index + 1}`)}</h3>
        <span class="work-status">${group.feasible ? t('补齐技能缺口', 'Fills the skill gaps') : t('仍有技能缺口', 'Some skill gaps remain')}</span></header>
      ${originalLanguageNote(group.covered_skills, group.missing_skills,
        group.candidates.map(({ display_name, role_id, skills }) => [display_name, roles.get(role_id), skills]))}
      <p><strong>${t('预计覆盖', 'Projected coverage')}</strong> · ${skills(group.covered_skills)}</p>
      <p><strong>${t('仍缺技能', 'Remaining gaps')}</strong> · ${skills(group.missing_skills)}</p>
      <ul class="plain-list">${group.candidates.map((item) => `<li>${applicationLink(result.project_id, item)} ·
        ${originalText(roles.get(item.role_id))} · ${t(`每周 ${item.weekly_hours} 小时`, `${item.weekly_hours} hours / week`)}
        · ${applicationStatus(item.application_status)}<p>${skills(item.skills)}</p></li>`).join('')}</ul>
      ${renderExplanation(explanations.get(index), group, result.project_id, roles)}
    </article>`).join('')
    : `<p class="work-note">${result.missing_skills.length ? t('暂未找到可补齐缺口的候选组合。', 'No candidate groups currently fill the gaps.')
      : t('当前成员已覆盖所需技能。', 'Current members cover the required skills.')}</p>`}
  </section>`
}
