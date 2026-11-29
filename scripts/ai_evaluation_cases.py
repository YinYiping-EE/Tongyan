"""Original synthetic projects and reference facts for the first AI comparison."""

DATASET_VERSION = "tongyan-ai-v1"

# Each record defines one public project, one article, and two independently checkable facts.
TOPICS = (
    ("flora", "校园植物图像整理", "ai", ("Python", "OpenCV"), 4, "样本整理",
     "整理植物照片并抽检标注一致性", "植物照片标注手册", (
         ("植物照片标注时，样本编号如何填写？", "样本编号按地点代号与当天采集顺序填写。"),
         ("植物照片标注遇到无法辨认的图像怎么办？", "无法辨认的图像放入复核清单，保留原始照片和拍摄日期。"),
     )),
    ("text", "校园活动文本分类", "ai", ("Python", "PyTorch"), 5, "文本标注",
     "建立活动描述的标签集并核对抽样结果", "活动文本标签核对指南", (
         ("活动文本标签遇到类别重叠时如何处理？", "类别重叠的记录交给第二位标注者复核，并保留两次判断。"),
         ("活动文本标签的复核表记录哪些信息？", "复核表记录原始文本编号、初始标签、最终标签和修改理由。"),
     )),
    ("data", "校园能耗数据整理", "ai", ("SQL", "Excel"), 4, "数据核对",
     "核对用电数据的口径和异常值，制作可追溯的汇总表", "能耗数据清洗手册", (
         ("能耗数据清洗时如何处理读数缺失？", "缺失读数标记为缺测，并保留原始单元格的位置。"),
         ("能耗数据清洗的异常读数应先核对什么？", "发现异常读数时先核对采集时间和计量单位。"),
     )),
    ("survey", "校园调查数据复盘", "ai", ("Excel", "Python"), 3, "问卷分析",
     "整理问卷编码并出具按有效样本计算的分析表", "问卷编码和统计说明", (
         ("问卷编码时如何保存多选题答案？", "多选题每个选项使用独立的二元字段，并保留原始选项顺序。"),
         ("问卷统计的比例分母按什么计算？", "每道题的比例分母使用该题的有效答卷数。"),
     )),
    ("access", "活动页面无障碍改进", "web", ("HTML", "CSS"), 3, "无障碍走查",
     "检查活动页面键盘操作并提交修复建议", "网页键盘走查记录", (
         ("网页键盘走查如何确认焦点顺序？", "只用 Tab 键逐项查看，确认焦点按阅读顺序移动。"),
         ("网页键盘走查发现焦点丢失如何记录？", "焦点丢失时记录出问题的控件、触发按键与复现路径。"),
     )),
    ("form", "社团值班报名页面", "web", ("JavaScript", "Vue"), 4, "表单交互",
     "实现值班报名表单、字段校验和提交回执", "报名表单校验说明", (
         ("报名表单校验发现必填缺失时如何提示？", "必填缺失的提示放在相应字段旁，并把焦点移到首个错误。"),
         ("报名表单校验遇到提交失败应保留什么？", "提交失败时保留用户已填写的字段和选项，供修正后重试。"),
     )),
    ("map", "校园活动地图原型", "web", ("React", "TypeScript"), 5, "地图界面",
     "展示活动地点、入口说明和列表视图", "地图地点信息维护说明", (
         ("地图地点信息发现名称重复时如何区分？", "名称重复的地点用楼栋编号与楼层共同区分。"),
         ("地图地点信息的入口变更应记录什么？", "更新入口后记录核对日期和负责确认的社团岗位。"),
     )),
    ("sensor", "温湿度采集装置", "hardware", ("Arduino", "C++"), 4, "传感器调试",
     "记录教室温湿度并核对传感器的采样结果", "传感器采样核对记录", (
         ("传感器采样核对时，两组记录怎样对齐？", "用同一采样时刻对齐设备读数和参考记录。"),
         ("传感器采样核对发现重复时间戳如何处理？", "将重复时间戳标记在异常表中，并保留原始读数。"),
     )),
    ("car", "巡线小车电路调试", "hardware", ("STM32", "C"), 5, "采样调试",
     "调试巡线传感器的读数、阈值和异常状态", "巡线读数检查手册", (
         ("巡线读数检查怎样设置初始阈值？", "先分别采集白底与黑线的读数，再根据两组范围确定初始阈值。"),
         ("巡线读数检查的每次记录包含哪些环境条件？", "每次记录包含照明条件、传感器安装高度和测试路段。"),
     )),
    ("clock", "实验室计时模块验证", "hardware", ("Verilog", "MATLAB"), 6, "时序核对",
     "核对计时模块复位后的计数行为并整理波形", "计时波形检查说明", (
         ("计时波形检查从哪里观察第一次计数？", "从复位释放后的第一个有效时钟沿观察计数输出。"),
         ("计时波形检查发现计数跳变时要保存什么？", "保留跳变前后的波形、时钟周期和对应测试编号。"),
     )),
)


def recommendation_cases():
    for index, (key, _, direction, skills, hours, role, goal, _, _) in enumerate(TOPICS):
        shorter = index % 2 == 0
        variants = (
            (skills, hours, True, "按已掌握技能和最低投入寻找新手岗位"),
            (skills[:1], hours + 1, False, "只有一项所需技能，希望找到可申请岗位"),
            ((), .5 if shorter else hours + 2, True, "以当前时间和兴趣寻找可入门岗位"),
        )
        for variant, (known, available, beginners, intent) in enumerate(variants, 1):
            yield {
                "id": f"rec-{key}-{variant}", "topic": key, "task": "recommendation",
                "goal": f"{intent}。想参与{goal}，优先考虑{role}。",
                "expected_empty": shorter and variant == 3,
                "input": {"skills": known, "directions": [direction], "weekly_hours": available,
                          "beginners": beginners, "limit_directions": True},
            }


def knowledge_cases():
    for key, *_, title, facts in TOPICS:
        for index, (question, evidence) in enumerate(facts, 1):
            yield {"id": f"qa-{key}-{index}", "topic": key, "task": "knowledge",
                   "goal": question, "reference_title": title, "reference_fact": evidence,
                   "input": {"question": question}}
