import { api, beijingDate, escape, pageLink, readId, reportLink, t } from './live-ui.js'
import { TongyanApiError } from './catalog-client.js'

const taskStates = {
  todo: ['待办', 'To do'],
  in_progress: ['进行中', 'In progress'],
  awaiting_review: ['待验收', 'Awaiting review'],
  completed: ['已完成', 'Completed'],
}
const taskEvents = {
  created: ['创建任务', 'Created'], edited: ['修改任务', 'Edited'], reassigned: ['重新分配', 'Reassigned'],
  started: ['开始任务', 'Started'], submitted: ['提交成果', 'Submitted'], returned: ['退回修改', 'Returned'],
  approved: ['验收通过', 'Approved'], assignee_departed: ['责任人离队', 'Assignee departed'],
}

const riskActions = {
  review_submission: ['成果已提交，优先核对验收标准并反馈结论。', 'The work is submitted. Review it against the acceptance criteria and respond.'],
  assign_owner: ['任务已逾期且没有责任人，先重新分配，再确认交付时间。', 'The task is overdue and unassigned. Assign it first, then confirm delivery timing.'],
  confirm_progress: ['任务已逾期，先和责任人核实剩余工作，再确认新的交付时间。', 'The task is overdue. Confirm the remaining work with the assignee before agreeing on a new deadline.'],
  split_deliverable: ['任务已逾期，先确认哪些成果可以提前验收，将剩余工作分开跟进。', 'The task is overdue. Identify what can be reviewed now and track the remaining work separately.'],
  review_prerequisite: ['前置成果已提交，先完成验收，再推进依赖它的任务。', 'The prerequisite has been submitted. Review it to clear the dependency.'],
  advance_prerequisite: ['前置任务仍未完成，先确认其交付时间和当前卡点。', 'The prerequisite is still open. Check its expected delivery time and current blockers.'],
}

const resourceStatus = {
  reported: ['有人反馈链接失效，等待核对', 'Reported as broken, awaiting review'],
  working: ['编辑者已确认链接可用', 'Editor confirmed the link works'],
  broken: ['链接已确认失效，请联系资料提交者更新', 'Link confirmed broken. Ask the contributor to update it.'],
}

const starterTasks = [
  ['确认工作范围', 'Confirm the scope'],
  ['完成首轮交付', 'Complete the first deliverable'],
  ['复核并归档成果', 'Review and archive the result'],
]

const batchValidationErrors = new Set([
  'HTTP_422', 'DUPLICATE_TASK_DRAFT', 'INVALID_DRAFT_PREREQUISITE', 'INVALID_PREREQUISITE',
  'TASK_CYCLE', 'TASK_AFTER_PROJECT_END', 'INVALID_ASSIGNEE',
])

const chinaMinute = (date) => date ? new Date(Date.parse(date) + 8 * 3600000).toISOString().slice(0, 16) : ''

function form(label, action, fields, saving, version, canSubmit = true) {
  return `<form data-collab="${action}" method="post" class="work-form">
    <fieldset ${saving ? 'disabled' : ''}>
      ${version ? `<input type="hidden" name="version" value="${version}">` : ''}
      <div class="form-grid">${fields}</div>
      <div class="form-actions"><button class="primary-button" type="submit" ${canSubmit ? '' : 'disabled'}>${label}</button></div>
    </fieldset>
  </form>`
}

function input(name, label, value, attributes) {
  return `<label class="field wide">${label}<input name="${name}" value="${escape(value)}" required ${attributes}></label>`
}

function area(name, label, value) {
  return `<label class="field wide">${label}<textarea required name="${name}" maxlength="2000">${escape(value)}</textarea></label>`
}

function externalLink(value, label) {
  if (!value || !/^https?:\/\//i.test(value)) return ''
  return `<a class="secondary-button" href="${escape(value)}" target="_blank" rel="noopener noreferrer">${label}</a>`
}

export function createCollaboration(projectId, view, params) {
  const taskId = readId(params.get('task'))
  const resourceId = readId(params.get('resource'))
  let tasks = []
  let tasksById = new Map()
  let resources = []
  let history = []
  let pendingBatch = null
  let batchStorageKey
  let aiAvailable = false
  let aiDrafts
  let riskExplanationAvailable = false
  let riskExplanation
  const draft = new Map()
  const link = (text, options = {}, style) => pageLink('team.html', text, { project: projectId, view, ...options }, style)
  const listTasks = () => api.tasks.list(projectId)

  function checkLink(value) {
    try {
      const url = new URL(value)
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return null
      return url
    } catch { return null }
  }

  function preview(value) {
    if (!value?.trim()) return ''
    const url = checkLink(value)
    if (!url) return '<p role="alert">' + t('请填写有效的 HTTP 或 HTTPS 链接。', 'Enter a valid HTTP or HTTPS link.') + '</p>'
    const previous = tasks.find(item => item.id !== taskId && checkLink(item.output_url)?.href === url.href)
    const same = tasksById.get(taskId)
    const unchanged = same?.status === 'awaiting_review' && checkLink(same.output_url)?.href === url.href
    const warn = unchanged ? t('与上次提交相同，请换成更正后的链接。', 'This is the previous submission. Enter the corrected link.')
      : previous ? t('这个链接也用于另一项任务，请核对材料', 'This link was also used for another task. Check the deliverable') +
        ' · ' + escape(previous.title) : ''
    return externalLink(url.href, t('预览成果', 'Preview submission') + ' · ' + escape(url.host)) +
      (warn ? '<p role="alert">' + warn + '</p>' : '')
  }

  function updatePreview(control) {
    const panel = control.form.querySelector('[data-submission-preview]')
    panel.innerHTML = preview(control.value)
    const current = tasksById.get(taskId)
    const url = checkLink(control.value)
    const same = current?.status === 'awaiting_review' && checkLink(current.output_url)?.href === url?.href
    control.form.querySelector('button[type="submit"]').disabled = !url || same
  }

  async function load() {
    if (view === 'tasks') {
      const username = api.auth.account()?.username
      if (username && !batchStorageKey) {
        batchStorageKey = JSON.stringify(['tongyan-task-batch', location.pathname, username, projectId])
        try {
          const saved = JSON.parse(sessionStorage.getItem(batchStorageKey))
          if (typeof saved?.id === 'string' && Array.isArray(saved.tasks) && saved.tasks.length) pendingBatch = saved
        } catch { /* Pending requests can still be retried without leaving the page. */ }
      }
      const board = await listTasks()
      tasks = board.items
      aiAvailable = Boolean(board.model_available)
      riskExplanationAvailable = Boolean(board.risk_explanation_available)
      tasksById = new Map(tasks.map((item) => [item.id, item]))
      history = tasksById.has(taskId) ? (await api.tasks.history(taskId)).items : []
      riskExplanation = null
    }
    if (view === 'resources') resources = (await api.resources.list(projectId)).items
  }

  function storeBatch(batch) {
    pendingBatch = batch
    if (!batchStorageKey) return
    try {
      if (batch) sessionStorage.setItem(batchStorageKey, JSON.stringify(batch))
      else sessionStorage.removeItem(batchStorageKey)
    } catch { /* Keep the in-memory request if storage is unavailable. */ }
  }

  function saveDraft(root) {
    for (const element of root.querySelectorAll('form[data-collab]')) {
      const values = new URLSearchParams()
      for (const control of element.elements) {
        if (!control.name) continue
        if (control.type === 'checkbox') {
          if (control.checked) values.append(control.name, control.value)
        } else if (control.multiple) {
          for (const option of control.selectedOptions) values.append(control.name, option.value)
        } else values.set(control.name, control.value)
      }
      draft.set(element.dataset.collab, values)
    }
  }

  function value(action, name, fallback) {
    return draft.get(action)?.get(name) ?? fallback ?? ''
  }

  function taskEditor(item, team, saving) {
    const deadline = chinaMinute(item?.deadline)
    const assignee = value('task', 'assignee', item?.assignee_membership_id)
    const selected = draft.has('task') ? draft.get('task').getAll('prerequisite') : (item?.prerequisite_ids ?? []).map(String)
    const editor = `
      ${input('title', t('任务名称', 'Task name'), value('task', 'title', item?.title), 'minlength="2" maxlength="60"')}
      ${area('deliverable', t('交付成果', 'Deliverable'), value('task', 'deliverable', item?.deliverable))}
      ${area('criteria', t('验收标准', 'Acceptance criteria'), value('task', 'criteria', item?.criteria))}
      ${input('deadline', t('任务截止（北京时间）', 'Task deadline (China time)'), value('task', 'deadline', deadline), 'type="datetime-local"')}
      <label class="field">${t('责任人', 'Assignee')}<select name="assignee" required>
        <option value="">${t('选择成员', 'Choose a member')}</option>
        ${team.members.map((member) => `<option value="${member.id}" ${String(member.id) === String(assignee) ? 'selected' : ''}>${escape(member.display_name)}</option>`).join('')}
      </select></label>
      ${tasks.some((task) => task.id !== item?.id) ? `<label class="field wide">${t('前置任务（可多选）', 'Prerequisites (multiple allowed)')}
        <select name="prerequisite" multiple size="4">
          ${tasks.filter((task) => task.id !== item?.id).map((task) => `<option value="${task.id}" ${selected.includes(String(task.id)) ? 'selected' : ''}>${escape(task.title)}</option>`).join('')}
        </select></label>` : ''}`
    return `<section class="work-panel"><h2>${item ? t('修改任务', 'Edit task') : t('新建任务', 'New task')}</h2>
      ${form(t('保存任务', 'Save task'), 'task', editor, saving, item?.version)}</section>`
  }

  function prerequisiteLinks(item) {
    return item.unfinished_prerequisite_ids.map((id) => {
      const title = tasksById.get(id)?.title ?? t(`任务 #${id}`, `Task #${id}`)
      return link(escape(title), { task: id }, 'text-button')
    }).join(t('、', ', '))
  }

  function riskAdvice(item) {
    if (riskExplanation?.task_id !== item.id || riskExplanation.version !== item.version) return ''
    return `<div class="task-risk-advice" role="group" aria-label="${t('AI 调整建议', 'AI recommendations')}" tabindex="-1" data-task-risk-result>
      <p class="work-note"><strong>${t('AI 调整建议', 'AI recommendations')}</strong></p>
      ${riskExplanation.recommendations.map(({ task_id: sourceId, action }) => {
        const source = tasksById.get(sourceId)
        const citation = source && sourceId !== item.id ? link(escape(source.title), { task: sourceId }, 'text-button') : ''
        return `<p>${citation ? `${citation} · ` : ''}${t(...riskActions[action])}</p>`
      }).join('')}
    </div>`
  }

  function taskRisks(owner, saving) {
    const risks = tasks.filter((item) => item.status !== 'completed' && (item.overdue || item.unfinished_prerequisite_ids.length))
      .sort((left, right) => Date.parse(left.deadline) - Date.parse(right.deadline) || left.id - right.id)
    if (!risks.length) return ''
    return `<section class="work-panel" aria-labelledby="task-risk-title">
      <h2 id="task-risk-title">${t('进度提醒', 'Task risks')}</h2>
      <ul class="activity-list">${risks.map((item) => `<li class="task-risk-row">
        <div><strong>${link(escape(item.title), { task: item.id }, 'text-button')}</strong>
          ${item.overdue ? `<span class="work-status expired">${t('已逾期', 'Overdue')}</span>` : ''}
          <p class="work-note">${t('责任人', 'Assignee')} · ${escape(item.assignee_name ?? t('未分配', 'Unassigned'))}
            ${item.assignee_departed ? t('（已离队）', ' (Departed)') : ''}</p>
          ${item.unfinished_prerequisite_ids.length ? `<p>${t('前置任务未完成', 'Unfinished prerequisites')} · ${prerequisiteLinks(item)}</p>` : ''}
        </div>
        <time datetime="${escape(item.deadline)}">${t('任务截止（北京时间）', 'Task deadline (China time)')} · ${beijingDate(item.deadline)}</time>
        ${owner && riskExplanationAvailable ? `<div class="task-risk-actions">
          <button class="text-button" type="button" data-explain-task-risk="${item.id}"
            aria-label="${t('AI 解读风险', 'Explain risk with AI')} · ${escape(item.title)}" ${saving ? 'disabled' : ''}>
            ${t('AI 解读风险', 'Explain risk with AI')}</button>
          ${riskAdvice(item)}
        </div>` : ''}
      </li>`).join('')}</ul>
    </section>`
  }

  function board(owner, saving) {
    return `<div class="work-shortcuts">${owner ? link(t('新建任务', 'New task'), { task: 'new' }, 'primary-button')
      + (pendingBatch ? link(t('核对上次批量保存', 'Review last batch'), { task: 'batch' })
        : link(t('批量新建', 'Create tasks in bulk'), { task: 'batch' })
          + (aiAvailable ? link(t('AI 任务草稿', 'AI task drafts'), { task: 'ai' }) : '')) : ''}</div>
      ${taskRisks(owner, saving)}
      <div class="task-board" style="grid-template-columns:repeat(auto-fit,minmax(min(100%, 13rem),1fr))">
        ${Object.entries(taskStates).map(([state, label]) => {
          const column = tasks.filter((item) => item.status === state)
          return `<section class="task-column"><h2>${t(...label)} <span>${column.length}</span></h2>
            ${column.map((item) => `<article class="task-item"><h3>${link(escape(item.title), { task: item.id }, 'text-button')}</h3>
              ${item.assignee_name ? `<p>${escape(item.assignee_name)}${item.assignee_departed ? t('（已离队）', ' (Departed)') : ''}</p>` : ''}
              ${item.overdue ? `<p>${t('已逾期', 'Overdue')}</p>` : ''}
              ${item.needs_reassignment ? `<p>${t('需要重新分配', 'Needs reassignment')}</p>` : ''}</article>`).join('')}
          </section>`
        }).join('')}
      </div>`
  }

  function batchRecovery(team, saving) {
    const items = pendingBatch.tasks.map((task) => {
      const member = team.members.find(({ id }) => id === task.assignee_membership_id)
      return `<li><strong>${escape(task.title)}</strong>
        <p class="work-note">${escape(member?.display_name ?? t('责任人已离队', 'Assignee no longer on team'))}
          · ${beijingDate(task.deadline)}</p></li>`
    }).join('')
    return `<section class="work-panel" tabindex="-1" aria-labelledby="batch-recovery-title" data-batch-recovery>
      <h2 id="batch-recovery-title">${t('核对上次批量保存', 'Review last batch')}</h2>
      <p class="work-note">${t('暂时无法确认这批任务是否已保存。重试会沿用原批次，已保存的任务不会重复创建。',
        'The save result is unknown. Retrying uses the original batch and will not duplicate tasks already saved.')}</p>
      <ul>${items}</ul>
      <form data-collab="retry-batch" method="post" class="work-shortcuts">
        <button class="primary-button" type="submit" ${saving ? 'disabled' : ''}>
          ${saving ? t('正在核对…', 'Checking…') : t('重试原批次', 'Retry original batch')}</button>
        ${link(t('返回看板', 'Back to task board'))}
      </form>
    </section>`
  }

  function taskBatch(team, saving) {
    if (pendingBatch) return batchRecovery(team, saving)
    const stored = draft.get('batch')
    const draftLabel = (id) => t(`草稿 ${id}`, `Draft ${id}`)
    const suggestions = aiDrafts ?? starterTasks.map((label, index) => ({ draft_id: index + 1, title: t(...label) }))
    const fields = suggestions.map((item, index) => {
      const id = item.draft_id
      const checked = stored ? stored.getAll('included').includes(String(id)) : !aiDrafts
      const field = (name, fallback) => value('batch', `${name}-${id}`, fallback)
      const selectedDeps = stored?.getAll(`depends-${id}`) ?? (item.draft_prerequisites ?? []).map(String)
      return `<section class="work-panel wide">
        <h3>${draftLabel(id)}</h3>
        <label class="check-option"><input type="checkbox" name="included" value="${id}" ${checked ? 'checked' : ''}>
          ${t('保存这项任务', 'Save this task')}</label>
        <fieldset class="form-grid" data-batch-fields ${checked ? '' : 'disabled'}>
          ${input(`title-${id}`, t('任务名称', 'Task name'), field('title', item.title), 'minlength="2" maxlength="60"')}
          ${area(`deliverable-${id}`, t('交付成果', 'Deliverable'), field('deliverable', item.deliverable))}
          ${area(`criteria-${id}`, t('验收标准', 'Acceptance criteria'), field('criteria', item.criteria))}
          ${input(`deadline-${id}`, t('任务截止（北京时间）', 'Task deadline (China time)'),
            field('deadline', chinaMinute(item.deadline)), 'type="datetime-local"')}
          <label class="field">${t('责任人', 'Assignee')}
            <select required name="assignee-${id}"><option value="">${t('选择成员', 'Choose a member')}</option>
              ${team.members.map((member) => `<option value="${member.id}" ${String(field('assignee', item.assignee_membership_id)) === String(member.id) ? 'selected' : ''}>${escape(member.display_name)}</option>`).join('')}
            </select></label>
          ${index ? `<label class="field wide">${t('本批前置任务（可多选）', 'Prerequisites from this batch (multiple allowed)')}
            <select name="depends-${id}" multiple size="${index + 1}">
              ${suggestions.slice(0, index).map((earlier) => `<option value="${earlier.draft_id}"
                ${selectedDeps.includes(String(earlier.draft_id)) ? 'selected' : ''}>${draftLabel(earlier.draft_id)}</option>`).join('')}
            </select></label>` : ''}
        </fieldset>
      </section>`
    }).join('')
    return `<h2>${aiDrafts ? t('AI 生成的任务草稿', 'AI-generated task drafts') : t('批量新建任务', 'Create tasks in bulk')}</h2>
      <p class="work-note">${t('编辑并勾选要加入看板的任务。需要的前置任务也要勾选。', 'Edit and select the tasks to add. Select any prerequisites they depend on.')}</p>
      ${form(t('确认保存所选任务', 'Save selected tasks'), 'batch', fields, saving,
        undefined, stored ? stored.getAll('included').length > 0 : !aiDrafts)}
      ${link(t('返回看板', 'Back to task board'))}`
  }

  function taskPlanning(team, saving) {
    if (aiDrafts || pendingBatch) return taskBatch(team, saving)
    return `<section class="work-panel">
      <h2>${t('AI 任务草稿', 'AI task drafts')}</h2>
      ${aiAvailable ? form(t('生成任务草稿', 'Generate drafts'), 'suggest-tasks', `<label class="field wide">
        ${t('本阶段目标或交付成果', 'Goal or deliverable for this stage')}
        <textarea name="stage_goal" minlength="2" maxlength="500" required>${escape(value('suggest-tasks', 'stage_goal'))}</textarea>
        <span class="work-note">${t('AI 根据项目目标、阶段成果和团队岗位生成可编辑草稿。',
          'AI uses the project goal, stage deliverable and team roles to suggest editable tasks.')}</span>
      </label>`, saving) : `<p>${t('AI 草稿暂不可用。', 'AI drafts are currently unavailable.')}</p>`}
      <div class="work-shortcuts">${link(t('批量新建', 'Create tasks in bulk'), { task: 'batch' })}
      ${link(t('返回看板', 'Back to task board'))}</div>
    </section>`
  }
  function taskDetail(item, team, member, owner, saving) {
    const assigned = team.members.find((entry) => entry.id === item.assignee_membership_id)
    const assigneeName = item.assignee_name ?? assigned?.display_name ?? t('未分配', 'Unassigned')
    const canEdit = owner && ['todo', 'in_progress'].includes(item.status)
    let action = ''
    if (item.assignee_membership_id === member.id) {
      if (item.status === 'todo') action = form(t('开始任务', 'Start task'), 'start', '', saving, item.version)
      const correcting = item.status === 'awaiting_review' && !item.overdue
      if (item.status === 'in_progress' || correcting) {
        const label = correcting ? t('更正成果链接', 'Update submission link') : t('提交成果', 'Submit deliverable')
        const hint = correcting
          ? t('任务截止前可以更正。负责人将验收最新链接，旧链接保留在任务记录中。',
            'Update before the task deadline. The owner reviews the latest link. Earlier links stay in task history.')
          : t('请打开链接，核对材料和访问权限后再提交。', 'Open the link and check its contents and access before submitting.')
        const field = input('output_url', t('本次应交', 'Required deliverable') + ' · ' + escape(item.deliverable),
          value('submit', 'output_url', item.output_url), 'type="url" maxlength="2048"')
        const entered = value('submit', 'output_url', item.output_url)
        const url = checkLink(entered)
        const changed = !correcting || checkLink(item.output_url)?.href !== url?.href
        const panel = '<div class="submission-preview wide" data-submission-preview aria-live="polite">' +
          preview(entered) + '</div>'
        action = form(label, 'submit', field + panel + '<p class="work-note wide">' + hint + '</p>',
          saving, item.version, Boolean(url && changed))
      }
    }
    if (owner && item.status === 'awaiting_review') {
      action += form(t('提交验收结果', 'Submit review'), 'review', `
        <label class="field">${t('验收结果', 'Decision')}<select name="decision">
          <option value="approve">${t('通过', 'Approve')}</option>
          <option value="return" ${value('review', 'decision') === 'return' ? 'selected' : ''}>${t('退回修改', 'Return for changes')}</option>
        </select></label>
        ${area('note', t('验收意见', 'Review notes'), value('review', 'note'))}`, saving, item.version)
    }
    return `<section class="work-panel">
      <header><h2>${escape(item.title)}</h2><span class="work-status">${t(...taskStates[item.status])}</span></header>
      <p>${t('责任人', 'Assignee')} · ${escape(assigneeName)}${item.assignee_departed ? t('（已离队）', ' (Departed)') : ''}</p>
      <p>${t('任务截止（北京时间）', 'Task deadline (China time)')} · ${beijingDate(item.deadline)} ${item.overdue ? t('· 已逾期', '· Overdue') : ''}</p>
      <p><strong>${t('交付成果', 'Deliverable')}</strong> · ${escape(item.deliverable)}</p>
      <p><strong>${t('验收标准', 'Acceptance criteria')}</strong> · ${escape(item.criteria)}</p>
      ${item.status !== 'completed' && item.unfinished_prerequisite_ids.length
        ? `<p><strong>${t('尚未完成的前置任务', 'Unfinished prerequisites')}</strong> · ${prerequisiteLinks(item)}</p>` : ''}
      ${externalLink(item.output_url, t('查看提交的成果', 'Open submitted deliverable'))}
      ${item.status === 'awaiting_review' ? `<p class="work-note">${owner
        ? t('请打开最新成果，按验收标准核对后通过或退回。', 'Check the latest work against the criteria, then approve or return it.')
        : t('成果已提交，等待负责人验收。可在下方查看每次提交及验收意见。', 'Submitted for review. See submissions and review notes below.')}</p>` : ''}
      ${item.status === 'completed' ? `<p class="work-note">${t('验收已通过。可查看下方记录，或返回看板继续其他任务。', 'Approved. Check the history below or return to the board for other tasks.')}</p>` : ''}
      ${action}
    </section>
    ${canEdit ? taskEditor(item, team, saving) : ''}
    <section class="work-panel"><h2>${t('任务记录', 'Task history')}</h2>
      <ol class="plain-list">${history.map((event) => {
        const correction = event.action === 'submitted' && event.before_state?.status === 'awaiting_review'
        const actionLabel = correction ? t('更正成果链接', 'Updated submission link')
          : Object.hasOwn(taskEvents, event.action) ? t(...taskEvents[event.action]) : event.action
        const assigneeChanged = event.action === 'reassigned' || event.action === 'assignee_departed'
        const unassigned = t('未分配', 'Unassigned')
        return `<li><strong>${escape(actionLabel)}</strong> · ${beijingDate(event.created_at)}
          ${event.actor_name ? `<span> · ${escape(event.actor_name)}</span>` : ''}
          ${assigneeChanged ? `<p>${t('责任人', 'Assignee')} · ${escape(event.previous_assignee_name ?? unassigned)} → ${escape(event.next_assignee_name ?? unassigned)}</p>` : ''}
          ${event.note ? `<p>${escape(event.note)}</p>` : ''}
          ${event.action === 'submitted' ? externalLink(event.after_state?.output_url,
            t('查看本次提交的成果', 'Open this submission')) : ''}</li>`
      }).join('')}</ol>
    </section>${link(t('返回看板', 'Back to task board'))}`
  }

  function resourcePanel(member, owner, saving) {
    const current = resources.find((entry) => entry.id === resourceId)
    const edit = current && (owner || current.author_id === member.user_id)
    return `<section class="work-panel"><h2>${edit ? t('修改资料', 'Edit resource') : t('添加共享资料', 'Add shared resource')}</h2>
      ${form(t('保存资料链接', 'Save resource'), 'resource', `
        ${input('name', t('资料名称', 'Resource name'), value('resource', 'name', edit ? current.name : ''), 'maxlength="100"')}
        ${input('url', t('资料链接', 'Resource URL'), value('resource', 'url', edit ? current.url : ''), 'type="url" maxlength="2048"')}
        ${area('description', t('资料说明', 'Description'), value('resource', 'description', edit ? current.description : ''))}`,
      saving, edit ? current.version : null)}
      ${edit ? `<div class="work-shortcuts">
        ${link(t('返回资料列表', 'Back to resources'))}
        ${externalLink(current.url, t('尝试打开当前链接', 'Try the current link'))}
        </div>
        ${form(t('保存链接状态', 'Save link status'), 'resource-review', `
          <label class="field">${t('链接核对结果', 'Link review result')}
            <select name="status" required>
              <option value="">${t('选择核对结果', 'Select a result')}</option>
              <option value="working">${t('确认可用', 'Confirm working')}</option>
              <option value="broken">${t('确认失效', 'Confirm broken')}</option>
            </select>
          </label>`, saving, current.version)}` : ''}
    </section>
    <section class="work-panel work-list"><h2>${t('共享资料', 'Shared resources')}</h2>
      ${resources.map((entry) => `<article class="work-row" id="resource-${entry.id}" tabindex="-1">
        <div class="row-content"><h3>${escape(entry.name)}</h3><p>${escape(entry.description)}</p>
          ${Object.hasOwn(resourceStatus, entry.link_status) ? `<p><strong>${t(...resourceStatus[entry.link_status])}</strong></p>` : ''}</div>
        <div class="row-actions">${entry.link_status === 'broken' ? '' : externalLink(entry.url, t('打开资料', 'Open resource'))}
          ${owner || entry.author_id === member.user_id ? link(t('编辑', 'Edit'), { resource: entry.id }) : ''}
          ${reportLink('resource', entry.id, { project: projectId, resource_version: entry.version })}</div>
      </article>`).join('') || `<p>${t('团队还没有共享资料。', 'No resources have been shared yet.')}</p>`}
    </section>`
  }

  function render(team, member, owner, saving) {
    if (view === 'resources') return resourcePanel(member, owner, saving)
    if (params.get('task') === 'new' && owner) return taskEditor(null, team, saving) + link(t('返回看板', 'Back to task board'))
    if (params.get('task') === 'batch' && owner) return taskBatch(team, saving)
    if (params.get('task') === 'ai' && owner) return taskPlanning(team, saving)
    const item = tasksById.get(taskId)
    return item ? taskDetail(item, team, member, owner, saving) : board(owner, saving)
  }

  async function submit(action, data) {
    if (action === 'explain-risk') {
      riskExplanation = null
      const explanation = await api.tasks.explainRisk(data, AbortSignal.timeout(30000))
      await load()
      riskExplanation = explanation
      return null
    }
    const value = (name) => data.get(name)?.trim() ?? ''
    const version = Number(data.get('version'))
    if (action === 'suggest-tasks') {
      aiDrafts = (await api.tasks.suggest(projectId, value('stage_goal'), AbortSignal.timeout(10000))).items
      draft.delete('batch')
      return null
    } else if (action === 'batch' || action === 'retry-batch') {
      if (!pendingBatch) {
        const selected = data.getAll('included').map(Number)
        if (!selected.length) throw new Error(t('请至少选择一项任务。', 'Select at least one task.'))
        const tasks = selected.map((id) => ({
          draft_id: id,
          title: value(`title-${id}`), deliverable: value(`deliverable-${id}`), criteria: value(`criteria-${id}`),
          deadline: value(`deadline-${id}`) + ':00+08:00', assignee_membership_id: Number(data.get(`assignee-${id}`)),
          draft_prerequisites: data.getAll(`depends-${id}`).map(Number),
        }))
        storeBatch({ id: crypto.randomUUID(), tasks })
      }
      const batch = pendingBatch
      try {
        const receipt = await api.tasks.createBatch(projectId, batch.id, batch.tasks)
        if (!Array.isArray(receipt?.task_ids) || receipt.task_ids.length !== batch.tasks.length ||
            !receipt.task_ids.every((id) => Number.isSafeInteger(id) && id > 0)) {
          throw new Error('Invalid task batch receipt')
        }
      } catch (error) {
        if (error instanceof TongyanApiError && error.code === 'TASK_BATCH_ALREADY_SAVED') {
          storeBatch(null)
          return {}
        }
        // Validation errors confirm that this payload was rejected. Timeouts and gateway errors do not.
        if (error instanceof TongyanApiError && error.requestId &&
            batchValidationErrors.has(error.code)) {
          if (!draft.has('batch')) {
            aiDrafts = batch.tasks
            const values = new URLSearchParams()
            for (const task of batch.tasks) {
              values.append('included', String(task.draft_id))
              for (const prerequisite of task.draft_prerequisites) {
                values.append(`depends-${task.draft_id}`, String(prerequisite))
              }
            }
            draft.set('batch', values)
          }
          storeBatch(null)
          throw error
        }
        if (error.status === 401 || ['OWNER_REQUIRED', 'TEAM_NOT_FOUND'].includes(error.code)) throw error
        throw new TongyanApiError(503, 'TASK_BATCH_UNCONFIRMED', 'Task batch receipt unavailable', null)
      }
      storeBatch(null)
      return {}
    } else if (action === 'task') {
      const previous = tasksById.get(taskId)
      const minute = value('deadline')
      const oldMinute = chinaMinute(previous?.deadline)
      const payload = {
        title: value('title'), deliverable: value('deliverable'), criteria: value('criteria'),
        deadline: minute === oldMinute && previous ? previous.deadline : minute + ':00+08:00',
        assignee_membership_id: Number(data.get('assignee')), prerequisite_ids: data.getAll('prerequisite').map(Number),
      }
      if (version) await api.tasks.edit(taskId, { ...payload, version })
      else {
        const created = await api.tasks.create(projectId, payload)
        return { task: created.id }
      }
    } else if (action === 'resource') {
      const payload = { name: value('name'), url: value('url'), description: value('description') }
      if (version) await api.resources.edit(resourceId, { ...payload, version })
      else await api.resources.add(projectId, payload)
      draft.delete(action)
      return {}
    } else if (action === 'resource-review') {
      await api.resources.reviewLink(resourceId, version, value('status'))
      draft.delete(action)
      await load()
      return null
    } else if (action === 'start') {
      await api.tasks.start(taskId, version)
    } else if (action === 'submit') {
      await api.tasks.submit(taskId, version, value('output_url'))
    } else if (action === 'review') {
      await api.tasks.review(taskId, version, value('decision'), value('note'))
    }
    draft.clear()
    await load()
    return null
  }

  return { load, render, saveDraft, submit, updatePreview }
}
