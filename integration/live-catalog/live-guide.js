import { drawPage, pageLink, setupPage, t } from './live-ui.js'

const root = document.querySelector('#work-root')

function section(title, steps, links = []) {
  return `<section class="work-panel">
    <h2>${title}</h2>
    <ol class="plain-list guide-steps">${steps.map((step) => `<li>${step}</li>`).join('')}</ol>
    ${links.length ? `<div class="work-shortcuts">${links.join('')}</div>` : ''}
  </section>`
}

function draw() {
  const access = section(t('注册与登录', 'Register and sign in'), [
    t('浏览器要求输入账号和密码时，使用组织者发放的试用站访问凭据。', 'If your browser asks for a username and password, use the pilot access credentials from your organizer.'),
    t('在工作台选择“使用邀请码注册”，填写自己的用户名、密码和单次邀请码。注册完成后，用刚创建的平台账号登录。', 'In the workspace, choose “Register with an invitation.” Enter your own username and password and a single-use invitation code. Then sign in with the account you created.'),
    t('在“个人资料”填写技能、感兴趣的方向和每周可投入时间。联系方式默认仅自己可见。', 'In “My profile,” add your skills, focus and available hours per week. Your contact details are private by default.'),
  ], [
    pageLink('workspace.html', t('使用邀请码注册', 'Register with an invitation'), { mode: 'register' }),
    pageLink('profile.html', t('填写个人资料', 'Complete my profile')),
  ])
  const join = section(t('找项目并申请', 'Find and apply to a project'), [
    t('打开项目库，根据是否接收新手、每周投入、类别或技能筛选，进入详情核对所需基础、职责、名额和截止时间。', 'Open the project catalog. Filter by beginner eligibility, weekly hours, category or skill. Check prerequisites, responsibilities, places and the deadline in the details.'),
    t('选择一个岗位并提交加入意向。回到工作台的“我的申请”查看审核进度。', 'Select a role and submit your application. Open “My applications” in the workspace to check its status.'),
    t('收到邀请后，核对岗位条件，再点“确认加入”。之后可在工作台的“我的团队”进入团队。', 'When invited, review the role requirements and choose “Confirm and join.” You can then open the team from “My teams.”'),
  ], [
    pageLink('projects.html', t('浏览项目库', 'Browse projects')),
    pageLink('workspace.html', t('查看我的申请', 'My applications'), { tab: 'applications' }),
  ])
  const recruit = section(t('发起项目并组队', 'Publish a project and build a team'), [
    t('从“我发起的项目”进入招募管理，填写项目简介、目标、预期成果和时间。逐个设置岗位的基础要求、人数与周投入。', 'Open recruitment from “My projects.” Fill in the summary, goal, expected outcome and dates. For each role, set its prerequisites, capacity and weekly hours.'),
    t('先保存草稿，检查后再确认发布。到“审核与团队”处理申请并发送邀请。学生确认后，成员和剩余名额会同步更新。', 'Save a draft, review it, then publish. Go to “Review and team” to handle applications and send invitations. Membership and available places update after the student confirms.'),
    t('需要修改招募时，可编辑岗位条件、暂停招募或结束招募。招募管理页可以查看已保存的版本和操作记录。', 'You can edit role requirements, pause or end recruitment. The recruitment page shows saved versions and activity.'),
  ], [
    pageLink('publish.html', t('发布招募', 'Create a project')),
    pageLink('workspace.html', t('我发起的项目', 'My projects'), { tab: 'manage' }),
  ])
  const team = section(t('分任务与共享资料', 'Assign tasks and share resources'), [
    t('从“我的团队”打开任务看板或共享资料。负责人可在看板设置交付成果、责任人、截止时间、前置任务和验收标准。', 'Open the task board or shared resources from “My teams.” Owners can set the deliverable, assignee, deadline, prerequisites and acceptance criteria on the board.'),
    t('责任人开始任务并提交成果链接。负责人验收，也可以填写意见后退回修改。', 'The assignee starts the task and submits a link to the output. The owner reviews it and can request changes with a note.'),
    t('在“共享资料”保存链接。发现链接打不开时，点击资料旁的“反馈问题”。资料提交者或负责人可核对状态并替换地址。', 'Save links in “Shared resources.” If one does not open, use “Report an issue” beside it. The contributor or owner can review its status and replace the address.'),
  ], [pageLink('workspace.html', t('查看我的团队', 'My teams'), { tab: 'teams' })])
  drawPage(root, t('试用指南', 'Pilot guide'), `<div class="work-single">${access}${join}${recruit}${team}</div>`)
}

setupPage(root, draw)
draw()
