"""AI OFFICE COMMAND CENTER: turns CEO instructions (Arabic or English) into routed work.

Routing is deterministic first (so it works and is auditable without spending tokens):
1. Data questions with a direct answer ("show overdue deliverables", "pending approvals") are answered from live data.
2. Workflow triggers ("today's executive briefing") run the corresponding workflow.
3. If a specific AI employee is named, the task goes straight to them (their manager reviews).
4. Otherwise the Project Manager receives the task, decomposes it and delegates (department hint attached).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.events import audit, publish
from app.models import Agent, Approval, ChatMessage, ChatSession, Task
from app.models.enums import TaskStatus as S
from app.orchestration import tasks as T

AGENT_ALIASES: dict[str, list[str]] = {
    "project-manager": ["project manager", "pm", "مدير المشاريع", "مديرة المشاريع", "مدير المشروع"],
    "technical-office-manager": ["technical office manager", "technical office", "tom", "المكتب الفني", "مدير المكتب الفني"],
    "architectural-engineer": ["architectural engineer", "architect", "المهندس المعماري", "المهندسة المعمارية", "معماري"],
    "structural-engineer": ["structural engineer", "المهندس الإنشائي", "إنشائي"],
    "mechanical-engineer": ["mechanical engineer", "hvac engineer", "المهندس الميكانيكي", "ميكانيكي"],
    "electrical-engineer": ["electrical engineer", "المهندس الكهربائي", "المهندسة الكهربائية", "كهربائي"],
    "plumbing-fire-engineer": ["plumbing", "firefighting engineer", "fire engineer", "مكافحة الحريق", "الصحي"],
    "bim-coordinator": ["bim coordinator", "منسق bim", "منسقة bim", "نمذجة معلومات البناء"],
    "quantity-surveyor": ["quantity surveyor", "qs", "حساب الكميات", "مهندس الكميات"],
    "specifications-engineer": ["specifications engineer", "specs engineer", "المواصفات"],
    "qaqc-engineer": ["qa/qc", "qaqc", "quality engineer", "الجودة"],
    "document-controller": ["document controller", "document control", "ضبط الوثائق", "مراقب الوثائق"],
    "marketing-manager": ["marketing manager", "مدير التسويق", "مديرة التسويق"],
    "linkedin-marketing-engineer": ["linkedin engineer", "linkedin", "لينكدإن", "لينكد ان"],
    "facebook-marketing-engineer": ["facebook engineer", "facebook", "فيسبوك", "فيس بوك"],
    "youtube-marketing-engineer": ["youtube engineer", "youtube", "يوتيوب"],
    "gmail-marketing-engineer": ["gmail engineer", "gmail", "incoming emails", "inbox", "البريد", "الإيميلات", "الايميلات"],
    "company-profile-engineer": ["company profile", "ملف الشركة", "بروفايل الشركة"],
    "tender-engineer": ["tender engineer", "tender", "rfp", "proposal", "مناقصة", "المناقصات", "عرض فني", "العرض الفني"],
}
DEPARTMENT_HINTS: list[tuple[str, list[str]]] = [
    ("technical", ["drawing", "design", "structural", "mep", "boq", "specification", "bim", "architectur", "engineering review",
                   "مخطط", "تصميم", "إنشائي", "معماري", "كميات", "مواصفات"]),
    ("marketing", ["marketing", "post", "campaign", "content", "video", "brand", "تسويق", "منشور", "حملة", "فيديو"]),
    ("business_development", ["tender", "proposal", "lead", "client", "opportunit", "email", "profile", "مناقصة", "عميل", "فرص", "عرض"]),
]
DIRECT_AGENT_PATTERNS = [r"\bask (the )?", r"\btell (the )?", r"\bhave (the )?", r"اطلب من", r"كلف", r"خلي", r"اجعل"]


@dataclass
class Routing:
    kind: str  # data_answer | workflow | direct_agent | project_manager
    agent_id: str | None = None
    department: str | None = None
    answer: str | None = None
    workflow_id: str | None = None


def detect_language(text: str) -> str:
    return "ar" if len(re.findall(r"[؀-ۿ]", text)) > len(text) * 0.2 else "en"


def _mentioned_agent(text: str) -> str | None:
    low = text.lower()
    best: tuple[int, str] | None = None
    for aid, aliases in AGENT_ALIASES.items():
        for a in aliases:
            idx = low.find(a)
            if idx >= 0 and (best is None or idx < best[0]):
                best = (idx, aid)
    if best is None:
        return None
    # Only route directly when the instruction addresses that employee (e.g. "Ask the LinkedIn Engineer ...")
    if any(re.search(p, low[: best[0] + 1]) for p in DIRECT_AGENT_PATTERNS) or best[0] == 0:
        return best[1]
    return None


def _department(text: str) -> str:
    low = text.lower()
    scores = {d: sum(1 for k in kws if k in low) for d, kws in DEPARTMENT_HINTS}
    best = max(scores, key=scores.get)
    return best if scores[best] else "project_management"


def _data_answer(db: Session, text: str, lang: str) -> str | None:
    low = text.lower()
    if re.search(r"overdue|متأخر", low):
        tasks = db.scalars(select(Task).where(Task.status == S.OVERDUE).order_by(Task.due_date)).all()
        if "engineering" in low or "هندس" in low:
            tasks = [t for t in tasks if t.department == "technical"]
        if not tasks:
            return "لا توجد مهام متأخرة حالياً." if lang == "ar" else "There are no overdue tasks right now."
        head = "| Task | Title | Assigned | Due |\n|---|---|---|---|"
        rows = [f"| {t.code} | {t.title} | {t.assigned_agent_id or '-'} | {t.due_date:%Y-%m-%d} |" for t in tasks]
        return ("المهام المتأخرة (من بيانات النظام الحية):\n\n" if lang == "ar" else "Overdue items (live system data):\n\n") + "\n".join([head, *rows])
    if re.search(r"pending approvals?|الموافقات المعلقة|بانتظار موافقتي", low):
        apps = db.scalars(select(Approval).where(Approval.status == "pending").order_by(Approval.id)).all()
        if not apps:
            return "لا توجد موافقات معلقة." if lang == "ar" else "No approvals are pending."
        return "\n".join(f"- #{a.id} [{a.gate_type}] {a.title}" for a in apps)
    return None


def route(db: Session, text: str) -> Routing:
    lang = detect_language(text)
    answer = _data_answer(db, text, lang)
    if answer:
        return Routing("data_answer", answer=answer)
    low = text.lower()
    if re.search(r"(executive|morning|management) (management )?briefing|الإحاطة|ملخص اليوم|موجز", low):
        return Routing("workflow", workflow_id="daily_morning_briefing")
    agent = _mentioned_agent(text)
    if agent and agent != "project-manager":
        a = db.get(Agent, agent)
        return Routing("direct_agent", agent_id=agent, department=a.department if a else None)
    return Routing("project_manager", agent_id="project-manager", department=_department(text))


def _title_from(text: str) -> str:
    first = re.split(r"[.\n؟?!]", text.strip())[0]
    return (first[:117] + "…") if len(first) > 120 else first or "CEO instruction"


def handle_command(db: Session, *, user_id: int, session: ChatSession, text: str,
                   project_id: int | None = None, attachments: list[int] | None = None) -> dict[str, Any]:
    msg = ChatMessage(session_id=session.id, role="user", content=text, meta={"attachments": attachments or []})
    db.add(msg)
    db.flush()
    lang = detect_language(text)
    r = route(db, text)
    audit(db, "user", user_id, "command.issued", "chat_session", session.id, routing=r.kind, agent=r.agent_id)
    reply_meta: dict[str, Any] = {"routing": r.kind}
    if r.kind == "data_answer":
        reply = r.answer
    elif r.kind == "workflow":
        from app.workflows.engine import run_workflow

        run = run_workflow(db, r.workflow_id, trigger="command")
        reply = run.output.get("markdown") or f"Workflow {r.workflow_id}: {run.status}"
        reply_meta.update(workflow_run_id=run.id)
    else:
        attach_note = ""
        if attachments:
            attach_note = "\n\nAttached documents (read with read_document): " + ", ".join(f"#{d}" for d in attachments)
        task = T.create_task(
            db, title=_title_from(text), description=text + attach_note, department=r.department or "project_management",
            assigned_agent_id=r.agent_id, project_id=project_id, created_by=f"user:{user_id}", source="command",
            command_id=msg.id, priority="high", due_date=datetime.now(timezone.utc) + timedelta(days=2),
            meta={"language": lang, "routing": r.kind},
        )
        agent = db.get(Agent, r.agent_id)
        if lang == "ar":
            reply = (f"تم استلام التعليمات وإسنادها إلى **{agent.name_ar or agent.name}** ({agent.position_ar or agent.position}) "
                     f"كمهمة {task.code}. سأعرض النتيجة المجمعة هنا عند اكتمالها.")
        else:
            reply = (f"Instruction received and assigned to **{agent.name}** ({agent.position}) as {task.code}. "
                     "The consolidated result will appear here when it is ready.")
        reply_meta.update(task_id=task.id, task_code=task.code, agent_id=agent.id)
    out = ChatMessage(session_id=session.id, role="system", content=reply, meta=reply_meta)
    db.add(out)
    db.flush()
    publish("chat_message", session_id=session.id)
    return {"routing": r.kind, "reply": reply, **reply_meta}
