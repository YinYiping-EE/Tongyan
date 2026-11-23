import { applicationStatus, escape, linkTo, t } from './live-ui.js'

const skills = (values) => escape(values.join(' / ')) || t('无', 'None')

export function renderCoverage(result) {
  const roles = new Map(result.roles.map((role) => [role.id, role.name]))
  return `<section class="work-panel">
    <h2>${t('团队技能覆盖', 'Team skill coverage')}</h2>
    <p class="work-note">${t('招募版本', 'Recruitment version')} ${result.recruitment_revision}</p>
    <p><strong>${t('项目所需技能', 'Required skills')}</strong> · ${skills(result.required_skills)}</p>
    <p><strong>${t('已覆盖技能', 'Covered skills')}</strong> · ${skills(result.covered_skills)}</p>
    <p><strong>${t('当前缺口', 'Current gaps')}</strong> · ${skills(result.missing_skills)}</p>
    <div class="work-divider"></div>
    <h3>${t('成员自述技能', 'Members’ reported skills')}</h3>
    <ul class="plain-list">${result.members.map((item) => `<li><strong>${escape(item.display_name)}</strong> · ${skills(item.skills)}</li>`).join('')}</ul>
    <h3>${t('岗位余量', 'Role availability')}</h3>
    <ul class="plain-list">${result.roles.map((role) => `<li><strong>${escape(role.name)}</strong> ·
      ${role.is_open ? t(`剩余 ${role.remaining_capacity} 个名额`, `${role.remaining_capacity} places left`) : t('岗位已关闭', 'Role closed')}
      · ${t(`每周最低 ${role.min_hours} 小时`, `From ${role.min_hours} hours per week`)}
      · ${skills(role.required_skills)}</li>`).join('')}</ul>
  </section>
  <section aria-labelledby="coverage-groups">
    <h2 id="coverage-groups">${t('候选组合', 'Candidate groups')}</h2>
    ${result.groups.length ? result.groups.map((group, index) => `<article class="work-panel">
      <header><h3>${t(`组合 ${index + 1}`, `Group ${index + 1}`)}</h3>
        <span class="work-status">${group.feasible ? t('补齐技能缺口', 'Fills the skill gaps') : t('仍有技能缺口', 'Some skill gaps remain')}</span></header>
      <p><strong>${t('预计覆盖', 'Projected coverage')}</strong> · ${skills(group.covered_skills)}</p>
      <p><strong>${t('仍缺技能', 'Remaining gaps')}</strong> · ${skills(group.missing_skills)}</p>
      <ul class="plain-list">${group.candidates.map((item) => {
        const name = item.display_name ?? t(`申请 #${item.application_id}`, `Application #${item.application_id}`)
        const address = linkTo('team.html', { project: result.project_id }) + '#application-' + item.application_id
        return `<li><a href="${escape(address)}">${escape(name)}</a> · ${escape(roles.get(item.role_id))} ·
          ${t(`每周 ${item.weekly_hours} 小时`, `${item.weekly_hours} hours / week`)} · ${applicationStatus(item.application_status)}
          <p>${skills(item.skills)}</p></li>`
      }).join('')}</ul>
    </article>`).join('')
    : `<p class="work-note">${result.missing_skills.length ? t('暂未找到可补齐缺口的候选组合。', 'No candidate groups currently fill the gaps.')
      : t('当前成员已覆盖所需技能。', 'Current members cover the required skills.')}</p>`}
  </section>`
}
