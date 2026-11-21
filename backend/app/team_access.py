from .db import row
from .recruitment import RecruitmentError


def team_access(db, project_id, user_id, *, owner=False, write=False):
    # Team mutations use the same project lock as acceptance and recruitment updates.
    lock = "FOR UPDATE OF p" if write else "FOR SHARE OF p"
    project = row(db, f"""SELECT p.* FROM projects p WHERE p.id=:p AND EXISTS (
        SELECT 1 FROM memberships m WHERE m.project_id=p.id AND m.user_id=:u AND m.left_at IS NULL
    ) {lock}""", p=project_id, u=user_id)
    if not project:
        raise RecruitmentError(404, "TEAM_NOT_FOUND", "团队不存在")
    # The first query may have waited for a concurrent departure.
    member = row(db, """SELECT * FROM memberships
        WHERE project_id=:p AND user_id=:u AND left_at IS NULL""", p=project_id, u=user_id)
    if not member:
        raise RecruitmentError(404, "TEAM_NOT_FOUND", "团队不存在")
    if owner and project.owner_id != user_id:
        raise RecruitmentError(403, "OWNER_REQUIRED", "此操作仅项目负责人可执行")
    return project, member
