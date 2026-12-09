/* Local UI translations. Original text nodes are retained so switching language
   does not rebuild controls, clear filters, close dialogs or replace user input. */
(() => {
  'use strict';
  const en = {
    '首页':'Home','项目库':'Projects','浏览项目库':'Browse projects','推荐项目':'Recommended projects','工作台':'Workspace','我的工作台':'My workspace',
    '已收藏，可在工作台继续查看。':'Saved. You can find it in your workspace.','已取消收藏。':'Removed from saved projects.',
    '浏览器无法保存，请允许网站存储后重试。':'Unable to save. Allow browser storage and try again.',

    '嵌入式 · 机器视觉 · AI 边缘部署':'Embedded systems · Computer vision · Edge AI',
    '基础培训 · 设备场地 · 学长学姐答疑':'Training · Lab facilities · Student mentoring',
    '车队围绕智能汽车与电子设计竞赛开展实践，提供基础培训、实验设备与学长学姐答疑。':'The team works on smart-car and electronic-design competitions, with foundational training, lab equipment and mentoring from experienced students.',
    '入门基础':'Getting started', 'C 语言、单片机、基础电路与 PCB。':'C programming, microcontrollers, basic circuits and PCB design.',
    '进阶方向':'Further directions', '运动控制、机器视觉、Agent 与 AI 边缘部署。':'Motion control, computer vision, agents and edge AI deployment.',
    '学习支持':'Learning support', '系统培训、实验场地、设备与竞赛经费支持。':'Structured training, lab space, equipment and competition funding.',
    '欢迎愿意学习、动手实践的同学；具体培训与纳新安排请查看车队官网。':'Students willing to learn and build are welcome. Check the team website for training and recruitment arrangements.',
    '访问车队官网':'Visit team website', '实验室 Q&A':'Lab Q&A', '查看纳新方式':'Recruitment information',
    '资料来源：车队官网 · 2026.10.18 核对':'Source: team website · Checked Oct 18, 2026',
    '社团与合作':'Clubs & partners', '社团名录':'Club directory', '社团':'Clubs', '经验库':'Experience library', '竞赛':'Competitions', 'AI 问答':'AI Q&A',
    '推荐社团':'Featured clubs', '查看全部社团':'Browse all clubs', '示例社团':'Demo club',
    '智能车 · 校园竞赛团队':'Smart cars · Campus competition team',
    '关联项目：校园植物识别原型':'Project: Campus Plant Recognition', 'Python 基础 · 每周 6 小时':'Python basics · 6 hours per week',
    '推荐经验':'Featured experience', '进入经验库':'Browse the library', 'AI 项目 · 入门指南':'AI projects · Getting started',
    '从标注规范、数据划分到一次图片整理练习，了解加入项目之前可以做哪些准备。':'Explore labeling conventions, dataset splits and a small image-organizing exercise to prepare for your first project.',
    '阅读全文':'Read article', '按方向查看团队与关联项目，合作单位与示例社团分别标注。':'Explore teams and projects by area. Partners and demo clubs are labeled separately.',
    '当前展示合作单位标识，具体招募信息以团队发布为准。':'Partner identity shown here. Refer to the team’s own announcements for recruitment details.',
    '搜索社团或项目':'Search clubs or projects', '没有找到匹配的社团':'No matching clubs found', '关联项目':'Related project',
    '名录中的社团与招募项目用于界面演示，不代表真实招募。':'The directory’s clubs and projects are demonstration entries, not live recruitment listings.',
    '按文章来源、版本和更新时间核对经验建议。':'Check sources, versions and update dates when reading advice.',
    '搜索经验文章':'Search experience articles', '没有找到匹配的文章':'No matching articles found', '清空搜索':'Clear search',
    '返回经验库':'Back to the library', '基于本文提问':'Ask about this article',
    '输入你的问题，或点击下方建议':'Enter your question or choose a suggestion below',
    '描述你的基础与时间':'Describe your skills and available time', '输入项目名称与问题':'Enter a project name and your question',
    '你想做什么项目？':'What kind of project would you like to join?', '你想问同研什么？':'What would you like to ask Tongyan?',
    '可以说说兴趣或技能，每周投入时间选填。':'Describe your interests or skills. Weekly availability is optional.',
    '可直接提问。登录后获取 AI 解答，回答下方可以继续追问。':'Ask a question in your own words. Sign in for an AI answer and follow up below it.',
    '项目招募':'Project openings', '经验资料':'Experience articles',
    '查看文章来源、版本与更新时间。':'Check article sources, versions and update dates.',
    '查看经验文章与引用来源':'Read articles and their sources',
    '跳到主要内容':'Skip to main content', '同研 Tongyan 首页':'Tongyan home', '同研 Tongyan':'Tongyan', '主导航':'Main navigation',
    '发现项目':'Discover', '经验与问答':'Experience & Q&A', '社团支持':'Clubs', '交互原型':'Prototype',
    '同研 Tongyan · 找到同伴，一起成长':'Tongyan · Find your team. Grow together.',
    '经验与问答 · 同研 Tongyan':'Experience & Q&A · Tongyan',
    'AI 陪你迈出探索的第一步':'Your first step, with AI', '找到同伴，':'Find your team. ',
    '让兴趣开始生长。':'Let your interests grow.',
    '从你的基础与时间出发，发现接收新手的项目，读懂推荐背后的理由。':'Discover beginner-friendly projects that fit your skills and schedule—with reasons you can understand.',
    'AI 对话搜索':'AI conversational search', '和同研聊聊，你想从哪里开始？':'Tell Tongyan where you would like to start.',
    '同研 AI':'Tongyan AI', '说说你的兴趣、已有基础和每周可投入时间…':'Share your interests, skills and available hours per week…',
    '对话类型':'Conversation mode', '找项目':'Find projects', '问经验':'Ask a question', '开始探索':'Start exploring', '提问同研':'Ask Tongyan',
    '试试这样问':'Try a question', '示例数据 · 本地交互演示，输入不会发送至 AI 服务':'Sample data · Local demo. Your input is not sent to an AI service.',
    '按方向、可投入时间和新手条件筛选项目库':'Filter the project catalog by focus, weekly hours and beginner options.',
    '输入项目名称或经验问题':'Enter a project name or a question', '查询项目招募和经验出处':'Look up recruitment details and published advice.',
    '数据项目怎么开始？':'Where do I start with a data project?', '第一次做数据类科研，应该怎么开始？':'How do I start my first data research project?',
    'Web 新手做什么？':'What can beginners do on a web project?', '第一次加入 Web 项目，可以先做什么？':'What should I do first on a web project?',
    '嵌入式项目怎么准备？':'How do I prepare for an embedded project?', '第一次参加嵌入式项目，要提前准备什么？':'How do I prepare for my first embedded project?',
    '同研 AI 回答':'Tongyan AI response', '从一个适合你的机会开始':'Start with an opportunity that fits', '发现你的第一个项目':'Discover your first project',
    '招募要求清晰，加入前心中有数':'Clear requirements. Know what to expect.', '项目筛选':'Project filters', '接收新手':'Beginner-friendly',
    '项目方向':'Project area', '全部方向':'All areas', '人工智能':'Artificial intelligence', '软件与 Web':'Software & Web', '嵌入式与硬件':'Embedded & hardware',
    '每周可投入时间':'Available hours per week', '每周投入时间':'Weekly commitment', '不超过 4 小时':'Up to 4 hours', '不超过 6 小时':'Up to 6 hours',
    '重置筛选':'Reset filters', '暂时没有同时符合这些条件的项目':'No projects match all your filters',
    '试试放宽方向或每周投入时间，再继续探索。':'Try a different project area or weekly time limit.',
    '同研的成长支持':'Support for your next step', '不止找到一个项目':'More than finding a project', '也找到成长的支持。':'Find support to grow.',
    'AI 解释每次推荐':'Recommendations explained', '适合在哪里，还需要准备什么':'Why it fits and how to prepare',
    '连接校园竞赛社团':'Connect with campus clubs', '找到愿意带新手的团队':'Meet teams that welcome beginners',
    '学长学姐经验库':'Student experience library', '有来源的经验，走得更踏实':'Practical advice with clear sources',
    '基于学长学姐的自建知识库':'Built from experienced students’ knowledge', '经验有出处，准备有方向':'Advice you can trace. A path to prepare.',
    '区分项目事实与学习建议':'Project facts, separate from learning advice', '同研 AI · 知识答疑':'Tongyan AI · Knowledge Q&A', '示例回答':'Sample answer',
    '我只有 Python 基础，参加植物识别项目要准备什么？':'I know basic Python. How should I prepare for the plant recognition project?',
    '可以先从数据整理做起。项目接收新手，但建议你在加入前补充两项基础。':'Start with data preparation. The project welcomes beginners; these two areas will help you get ready.',
    '项目要求':'Project requirements',
    '掌握 Python 语法、列表与文件读写；每周投入约 6 小时，先参与数据整理与基础实验。':'Know Python syntax, lists and file operations. Allow about 6 hours a week, starting with data preparation and basic experiments.',
    '查看引用1':'View citation 1', '查看引用2':'View citation 2', '先理解数据标注与划分':'Understand data labeling and splits',
    '了解标签一致性，以及训练集、验证集的区别，再尝试整理一小份样本。':'Learn about consistent labels and the difference between training and validation sets, then organize a small sample.',
    '用一个小练习确认自己的起点':'Try a small exercise to check your starting point',
    '读取图片文件夹，统计每类图片数量，把不确定的地方记下来，再向项目负责人确认分工。':'Read an image folder, count images by category and note your questions. Then discuss your role with the project lead.',
    '以上学习路径是准备建议；能否加入由团队确认。知识库不代替当前招募状态，请查看项目详情。':'These are preparation suggestions. The team decides admission; check project details for the current recruitment status.',
    '查看对应项目':'View project', '继续追问':'Ask a follow-up', '回答依据与来源':'Answer references and sources', '本次回答依据':'Sources for this answer', '2 条来源':'2 sources',
    '项目招募信息':'Project listing', '校园植物识别原型 · 新手岗位':'Campus Plant Recognition · Beginner role',
    '基础要求 / 时间投入 / 工作内容':'Prerequisites / Time / Responsibilities', 'v1.2 · 2026.10.16 更新':'v1.2 · Updated Oct 16, 2026',
    '学长学姐经验':'Student experience', '从数据整理开始的 AI 项目入门':'Getting Started in AI Through Data Preparation',
    '同研示例编辑组 · 授权状态示例':'Tongyan demo editors · Sample authorization status', 'v1.0 · 2026.10.15 更新':'v1.0 · Updated Oct 15, 2026',
    '把走过的路，留给后来的人。':'Pass your experience forward.',
    '收录社团与学长学姐的实践经验，标明来源、版本和更新时间，让每一次提问都能追溯。':'Practical experience from clubs and students, with sources, versions and update dates for traceable answers.',
    '浏览示例知识库':'Browse the sample library', '同研 Tongyan · 校园科研竞赛与项目组队平台':'Tongyan · Campus research, competitions and project teams',
    '交互原型 · 示例数据':'Interactive prototype · Sample data', '同研 · 项目详情':'Tongyan · Project details', '关闭弹窗':'Close dialog',
    '合作单位':'Partner', '福州大学206智能车队':'Fuzhou University 206 Smart Car Team', '福州大学206智能车队标志':'Fuzhou University 206 Smart Car Team logo',
    '校园植物识别原型':'Campus Plant Recognition', '人工智能 · 学生科研':'AI · Student research', 'AI 实践社 · 示例社团':'AI Practice Club · Demo club',
    '用图像识别，认识校园里的一草一木。':'Explore campus plants through image recognition.', 'Python 语法、列表与文件读写':'Python syntax, lists and file operations',
    '数据整理与基础模型实验':'data preparation and basic model experiments', '计算机视觉':'Computer vision',
    'Python 基础相符，每周 6 小时满足岗位要求。':'Your Python basics and 6 hours per week fit this role.', '了解数据集划分与标注规范。':'Learn dataset splitting and labeling conventions.',
    '校园活动信息站':'Campus Events Hub', '软件与 Web · 课程项目':'Software & Web · Course project', '开发者社 · 示例社团':'Developers Club · Demo club',
    '把校园活动变成一个好用的信息入口。':'Build a useful home for campus events.', 'HTML 与 CSS 入门':'basic HTML and CSS',
    '页面组件开发与手机端适配':'UI component development and mobile layouts', 'Web 开发':'Web development', '页面设计':'Page design',
    '想尝试前端开发？先了解页面基础与组件分工。':'Interested in frontend work? Start with page basics and component responsibilities.',
    '熟悉 HTML 结构、CSS 布局与响应式页面。':'Get familiar with HTML, CSS layouts and responsive pages.',
    '校园微环境观测':'Campus Environment Monitor', '嵌入式与硬件 · 实践项目':'Embedded & hardware · Practical project', '创客社 · 示例社团':'Makers Club · Demo club',
    '从一枚传感器开始，观察身边的环境。':'Start with one sensor and explore your surroundings.', 'C 语言基础、简单电路知识':'basic C programming and circuit knowledge',
    '传感器数据采集与实验记录':'sensor data collection and experiment logs', '嵌入式':'Embedded systems', '数据采集':'Data collection',
    '适合对硬件感兴趣的同学，加入前需确认电路基础。':'For students interested in hardware. Check the circuit prerequisites before applying.',
    '掌握开发板接线与串口读取的基本操作。':'Practice development-board wiring and reading serial data.',
    'Python 新手能参加什么？':'What can a Python beginner join?', '想试试 Web 开发':'I want to try web development', '每周只有 4 小时':'I have 4 hours a week',
    '我会 Python，每周可以投入 6 小时，想参加接收新手的 AI 项目。':'I know Python and have 6 hours a week. I would like to join a beginner-friendly AI project.',
    '我了解 HTML 和 CSS，每周能投入 6 小时，想参加 Web 开发项目。':'I know HTML and CSS and have 6 hours a week. I would like to join a web project.',
    '我有 C 语言和电路基础，每周能投入 4 小时，想试试嵌入式项目。':'I know C programming and basic circuits and have 4 hours a week. I would like to try an embedded project.',
    '加入 AI 项目要准备什么？':'How do I prepare for an AI project?', '新手能从哪些任务开始？':'What tasks can a beginner start with?', '如何判断项目适不适合我？':'How do I know if a project fits?',
    '新手参加植物识别项目，可以从哪些任务开始？':'What tasks can a beginner start with in the plant recognition project?',
    '如何判断植物识别项目适不适合我？':'How do I know if the plant recognition project is right for me?',
    '有不懂的地方，问问走过这条路的人。':'Learn from people who have been there.', 'AI × 学长学姐的实践经验':'AI × Experience from fellow students',
    '每一个起步的问题，':'Every beginner’s question ', '都值得认真回答。':'deserves a thoughtful answer.',
    '从项目要求到学习准备，让有来源的经验帮你走好下一步。':'From project requirements to preparation, take your next step with advice you can trace.',
    '取消收藏':'Remove bookmark: ', '收藏':'Bookmark: ', '招募中':'Recruiting', '所需基础':'Prerequisites',
    '推荐理由 · 基于示例画像':'Why it fits · Sample profile', '探索提示':'Getting started', '查看项目':'View project',
    '已加入本次体验的收藏，刷新页面后清除。':'Bookmarked for this demo session. Bookmarks clear on reload.', '已取消本次体验的收藏。':'Bookmark removed.',
    '项目详情 · 示例数据':'Project details · Sample data', '招募中 · 示例状态':'Recruiting · Sample status', '加入后负责':'Responsibilities', '每周投入':'Weekly commitment',
    '剩余名额':'Places remaining', '截止时间':'Deadline', '加入前，可以先做这些准备':'Before joining, prepare these basics',
    '向负责人说明已有基础与可投入时间，确认任务安排后再决定加入。AI 推荐不会自动提交申请。':'Discuss your skills, available time and responsibilities with the lead before deciding. AI recommendations never submit an application for you.',
    '查看招募来源':'View listing source', '体验申请流程':'Try applying', '来源详情 · 项目招募信息':'Source details · Project listing',
    '这是用于演示“回答可追溯”的本地招募条目。':'This local sample listing demonstrates how an answer can be traced to its source.',
    '版本':'Version', '更新时间':'Updated', '发布方':'Publisher', '原始来源':'Original source', '同研本地原型 · 项目招募示例':'Tongyan local prototype · Sample listing',
    '使用范围':'Usage', '仅用于界面演示，不代表真实招募':'UI demonstration only; not a real recruitment listing', '引用内容':'Referenced content',
    '当前剩余名额、招募状态以项目详情中的业务数据为准；知识文章不作为实时名额依据。':'Check project details for remaining places and recruitment status. Knowledge articles are not a live source of availability.',
    '打开项目详情':'Open project details', '来源详情 · 学长学姐经验':'Source details · Student experience', '作者':'Author', '同研示例编辑组':'Tongyan demo editors',
    '版本 / 更新':'Version / Updated', '本地原型自编的经验条目':'Experience article written for this local prototype', '授权说明':'Authorization',
    '演示用内容；未引用真实学长学姐投稿':'Demo content; no actual student submissions are quoted', '先做一件可以完成的小事':'Start with one manageable task',
    '学习标签一致性与训练集、验证集划分的概念，再读取一个图片文件夹，统计每类图片数量，并记录异常样本。':'Learn consistent labeling and training/validation splits. Read an image folder, count each category and record unusual samples.',
    '带着问题与团队沟通':'Bring your questions to the team',
    '把已有技能、每周可投入时间和练习过程中遇到的问题整理成简短说明。确认实际任务后，再有针对性地补充知识。':'Summarize your skills, weekly availability and questions from your practice. Confirm your actual role, then focus on what you need to learn.',
    '本文是学习建议示例，不保证录取或完成项目，也不替代具体团队的要求。':'This is sample learning advice, not a guarantee of admission or completion. The team’s requirements still apply.',
    '向同研继续提问':'Ask Tongyan a follow-up', '社团支持 · 演示名录':'Clubs · Demo directory', '找到愿意带你开始的团队':'Meet teams that help you get started',
    '社团入口连接招募项目、入门资料和经验支持。以下均为示例社团，未表示已建立真实合作。':'Explore sample club listings, starter resources and experience. The demo clubs below do not imply actual partnerships.',
    'AI 实践社':'AI Practice Club', '开发者社':'Developers Club', '创客社':'Makers Club', '经验库 · 本地示例':'Experience library · Local demo',
    '让经验成为下一次出发的起点':'Turn experience into your next starting point',
    '按项目方向沉淀可引用的资料，并记录作者、来源、授权范围、版本和更新时间。':'Organize reference material by project area, with authors, sources, permissions, versions and update dates.',
    '入门指南 · AI 项目':'Getting started · AI projects', '同研示例编辑组 · v1.0 · 2026.10.15 更新':'Tongyan demo editors · v1.0 · Updated Oct 15, 2026',
    '阅读示例文章':'Read sample article', '原型只收录这一篇自编演示条目，不展示未经授权的真实投稿。':'This prototype contains one original demo article and no unauthorized student submissions.',
    '确认申请 · 本地流程演示':'Confirm application · Local demo', '这次体验会发生什么':'What happens in this demo',
    '点击确认仅展示模拟结果，不向团队发送资料，不产生真实申请，也不会自动加入团队。':'Confirming shows a simulated result only. No information is sent, no real application is created and you will not join a team automatically.',
    '返回查看':'Back to details', '确认模拟申请':'Confirm demo application', '流程演示结果':'Demo result', '已完成申请确认演示':'Application demo complete',
    '模拟状态：已申请，等待团队确认。':'Simulated status: applied, awaiting team confirmation.',
    '没有发送真实申请或个人资料。正式产品中，提交后仍需团队审核并确认，AI 不会代替你做决定。':'No real application or personal data was sent. In the planned product, the team must review and confirm applications; AI does not decide for you.',
    '返回项目':'Back to project', '本地示例回答':'Local sample answer', '收起回答':'Dismiss answer',
    '你每周大约能投入多少小时？补充可投入时间和已有基础后，才能判断岗位要求是否适合你。':'How many hours can you spend each week? Share your availability and skills so we can check the role requirements.',
    '例如：我会 Python，每周能投入 6 小时，想尝试 AI 项目。':'For example: I know Python and have 6 hours a week for an AI project.',
    '请填写合理的每周投入时间（大于 0 且不超过 168 小时），再继续查找项目。':'Enter a weekly commitment greater than 0 and no more than 168 hours.',
    '已经了解你的时间安排。请再说说学过哪些技能，例如 Python、HTML / CSS，或 C 语言与电路基础。我会据此解释你与岗位的匹配点。':'Thanks for sharing your availability. What skills have you learned—Python, HTML/CSS, or C and basic circuits? This helps explain which roles may fit.',
    '本地演示按关键词匹配三个示例岗位，不是真实模型推理。':'This local demo matches keywords against three sample roles; it does not run an AI model.',
    '当前示例中，没有同时满足你的基础与时间条件的岗位。可以先浏览项目要求或询问准备方向，不建议为了匹配而夸大可投入时间。':'No sample role fits both your skills and available time. Browse the requirements or ask how to prepare; keep your availability realistic.',
    '结论仅覆盖本地 3 个示例项目，不代表校内没有其他机会。':'This result covers only three local samples, not every opportunity on campus.',
    '核对岗位要求':'Check role requirements', '候选结果来自本地规则演示；不提供录取承诺，也不自动提交申请。':'Results come from local demo rules. They do not guarantee admission or submit an application.',
    '当前本地知识库只有“植物识别项目入门”示例，暂时没有足够依据回答这个问题。':'The local library only covers getting started with the plant recognition project. There is not enough evidence to answer this question.',
    '可以查看已有来源，或补充更具体的项目名称和问题。正式产品应在依据不足时明确说明，不生成没有来源的结论。':'Check the available sources or provide a more specific project and question. The planned product should clearly disclose insufficient evidence rather than invent an answer.',
    '查看已有示例资料':'View sample resources', '可以先从数据整理开始。':'Start with data preparation.',
    '示例项目需要 Python 语法、列表与文件读写基础，每周投入约 6 小时。':'The sample project requires Python syntax, lists and file operations, with about 6 hours a week.',
    '查看项目引用':'View project citation', '查看经验引用':'View experience citation',
    '建议先了解数据标注、训练集与验证集划分，再做“读取图片文件夹并统计数量”的小练习，把遇到的问题带给团队负责人。':'Learn data labeling and training/validation splits, then practice reading an image folder and counting files. Discuss your questions with the team lead.',
    '项目要求与学习建议分别标明来源；实时招募名额需查看项目详情。此为本地固定示例回答。':'Project facts and learning advice have separate sources. Check project details for availability. This is a fixed local sample answer.',
    '阅读经验来源':'Read advice source', '核对项目要求':'Check project requirements', '先说说你的问题，或选择一个示例提问。':'Enter a question or choose a sample prompt.',
    '正在整理示例项目与来源':'Preparing sample projects and sources',
  };
  const phrases = Object.keys(en).sort((a,b)=>b.length-a.length);
  function english(value) {
    const source = value.trim();
    if (Object.hasOwn(en,source)) return value.replace(source,en[source]);
    const rules = [
      [/^(\d+) 个示例项目$/,(_,n)=>`${n} sample project${n==='1'?'':'s'}`],
      [/^每周 (\d+) 小时$/,(_,n)=>`${n} hours / week`],
      [/^剩余 (\d+) 个名额$/,(_,n)=>`${n} place${n==='1'?'':'s'} left`],
      [/^(\d+) 小时$/,(_,n)=>`${n} hours`],
      [/^(\d+) 人（示例业务数据）$/,(_,n)=>`${n} people (sample data)`],
      [/^(.+) 截止 · 示例$/,(_,date)=>`Deadline ${date} · Sample`],
      [/^确认申请「(.+)」？$/,(_,name)=>`Apply to ${english(name)}?`],
      [/^你需要具备(.+)，每周可投入约 (.+) 小时。请先核对条件，再由你主动确认。$/,(_,skills,h)=>`You need ${english(skills)} and about ${h} hours a week. Check the requirements before confirming.`],
      [/^项目接收具备(.+)的新手，每周投入约 (.+) 小时，参与(.+)。$/,(_,skills,h,duty)=>`Beginners with ${english(skills)} are welcome. Spend about ${h} hours a week on ${english(duty)}.`],
      [/^在当前示例项目中，找到 (\d+) 个可以进一步了解的机会。以下理由基于你刚填写的基础与时间，请核对完整岗位要求。$/,(_,n)=>`Found ${n} sample opportunit${n==='1'?'y':'ies'} to explore. The reasons below use the skills and availability you entered. Check the full requirements.`],
      [/^匹配依据：你提到的技能与岗位方向相关，每周 (.+) 小时满足 (.+) 小时的投入要求。$/,(_,available,needed)=>`Why it fits: your skills relate to this role, and your ${available} hours per week meet its ${needed}-hour requirement.`],
      [/^仍需核对：(.+)。准备建议：(.+)$/,(_,skills,prep)=>`Check these prerequisites: ${english(skills)}. Preparation: ${english(prep)}`],
    ];
    for(const [pattern,replace] of rules) if(pattern.test(source)) return value.replace(source,source.replace(pattern,replace));
    let result=value;
    for(const phrase of phrases) if(result.includes(phrase)) result=result.split(phrase).join(en[phrase]);
    return result.replace(' · 新手岗位',' · Beginner role').replace(' · 新手任务与入门资料',' · Beginner tasks and starter resources');
  }
  let stored;
  try {stored=localStorage.getItem('tongyan-language');} catch { /* Storage may be blocked in local previews. */ }
  const requested=new URLSearchParams(location.search).get('lang');
  let language=(requested==='en'||requested==='zh')?requested:(stored==='en'?'en':'zh');
  const texts=new WeakMap(),attributes=new WeakMap();
  function text(value){return language==='en'?english(value):value;}
  function localize(root=document) {
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    let node;
    while((node=walker.nextNode())){
      if(node.parentElement?.closest('script,style,textarea,#language-toggle,[data-original-text]'))continue;
      let record=texts.get(node);
      if(!record||node.nodeValue!==record.last)record={original:node.nodeValue};
      record.last=text(record.original);node.nodeValue=record.last;texts.set(node,record);
    }
    const elements=[...(root instanceof Element?[root]:[]),...root.querySelectorAll('[aria-label],[placeholder],[alt],[title]')];
    for(const element of elements){
      if(element.closest('#language-toggle,[data-original-text]'))continue;
      const records=attributes.get(element)||{};
      for(const attr of ['aria-label','placeholder','alt','title']){
        if(attr==='placeholder'&&element.hasAttribute('data-rotating-prompt'))continue;
        if(!element.hasAttribute(attr))continue;
        const current=element.getAttribute(attr);
        let record=records[attr];
        if(!record||current!==record.last)record={original:current};
        record.last=text(record.original);element.setAttribute(attr,record.last);records[attr]=record;
      }
      attributes.set(element,records);
    }
  }
  function updatePage(){
    document.documentElement.lang=language==='en'?'en':'zh-CN';
    localize(document);
    const toggle=document.getElementById('language-toggle');
    toggle.textContent=language==='en'?'中文':'EN';
    toggle.lang=language==='en'?'zh-CN':'en';
    toggle.setAttribute('aria-label',language==='en'?'切换为中文':'Switch to English');
    const directory=new URL('./',location.href).pathname;
    document.querySelectorAll('a[href]').forEach(link=>{
      const url=new URL(link.getAttribute('href'),location.href);
      if(url.origin===location.origin && url.pathname.startsWith(directory) &&
        /^(?:index|clubs|library|competition|competitions|projects|profile|workspace|apply|publish|team|match|manage|feedback|guide|admin)\.html$/.test(url.pathname.slice(directory.length))){
        url.searchParams.set('lang',language);link.href=url.href;
      }
    });
    document.dispatchEvent(new Event('tongyan:languagechange'));
  }
  function init(){
    updatePage();
    document.getElementById('language-toggle').addEventListener('click',()=>{
      const input=document.getElementById('ai-input');
      const example=input && !document.body.hasAttribute('data-live-home')
        && Object.keys(en).find(key=>input.value===key||input.value===en[key]);
      language=language==='en'?'zh':'en';
      if(example)input.value=text(example);
      try{localStorage.setItem('tongyan-language',language);}catch{/* Optional persistence. */}
      const url=new URL(location.href);url.searchParams.set('lang',language);
      try{history.replaceState(null,'',url);}catch{/* file:// can restrict history updates. */}
      updatePage();
    });
  }
  window.TongyanI18n={text,translate:(value,locale)=>locale==='en'?english(value):value,localize,init,get language(){return language;}};
})();
