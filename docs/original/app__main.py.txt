from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import SESSION_COOKIE
from app.db import Base, engine, get_db, utcnow
from app.models import (
    ApiToken,
    AutomationEvent,
    AutomationRule,
    BusinessHours,
    CannedReply,
    Channel,
    ChannelType,
    Customer,
    InboundMessage,
    MessageKind,
    Role,
    SLA,
    Session as UserSession,
    Team,
    TeamMember,
    Ticket,
    TicketMessage,
    TicketFollower,
    TicketPriority,
    TicketStatus,
    TicketTagLink,
    User,
)
from app.permissions import STAFF_ROLES, can_reply_externally, require_roles, require_staff
from app.security import hash_token, new_token, session_expiry, verify_password
from app.services import (
    add_message,
    apply_ticket_updates,
    audit,
    build_ticket_filters,
    create_ticket,
    default_business_hours,
    get_or_create_customer,
    get_ticket,
    merge_customers,
    merge_tickets,
    report_csv,
    report_summary,
    require_ticket_access,
    run_automations,
    seed_database,
    serialize_ticket,
    split_ticket,
    staff_ticket_query,
)


templates = Jinja2Templates(directory="app/templates")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_database(db)
        db.commit()
    yield


app = FastAPI(title="Help Desk MVP", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request.state.request_id = request.headers.get("x-request-id", uuid.uuid4().hex)
    response = await call_next(request)
    response.headers["x-request-id"] = request.state.request_id
    return response


def resolve_token_user(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    token_hash = hash_token(token)
    session = db.scalar(
        select(UserSession)
        .where(UserSession.token_hash == token_hash, UserSession.expires_at > utcnow())
        .options(joinedload(UserSession.user).joinedload(User.teams))
    )
    if session:
        session.last_seen_at = utcnow()
        return session.user
    api_token = db.scalar(select(ApiToken).where(ApiToken.token_hash == token_hash).options(joinedload(ApiToken.user).joinedload(User.teams)))
    if api_token:
        api_token.last_used_at = utcnow()
        return api_token.user
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    auth = request.headers.get("authorization")
    bearer = auth.split(" ", 1)[1] if auth and auth.lower().startswith("bearer ") else None
    cookie_token = request.cookies.get(SESSION_COOKIE)
    user = resolve_token_user(db, bearer or cookie_token)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return user


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    auth = request.headers.get("authorization")
    bearer = auth.split(" ", 1)[1] if auth and auth.lower().startswith("bearer ") else None
    cookie_token = request.cookies.get(SESSION_COOKIE)
    user = resolve_token_user(db, bearer or cookie_token)
    return user if user and user.is_active else None


def get_staff_user(user: User = Depends(get_current_user)) -> User:
    require_staff(user)
    return user


def get_admin_user(user: User = Depends(get_current_user)) -> User:
    require_roles(user, Role.INSTANCE_ADMIN, Role.SUPPORT_MANAGER)
    return user


def get_customer_user(user: User = Depends(get_current_user)) -> User:
    require_roles(user, Role.CUSTOMER)
    return user


@app.get("/", response_class=HTMLResponse)
def home(request: Request, user: User | None = Depends(get_optional_user)):
    return templates.TemplateResponse("index.html", {"request": request, "user": user})


@app.get("/app", response_class=HTMLResponse)
def staff_workspace(request: Request, user: User = Depends(get_staff_user)):
    return templates.TemplateResponse("staff.html", {"request": request, "user": user})


@app.get("/admin", response_class=HTMLResponse)
def admin_workspace(request: Request, user: User = Depends(get_admin_user)):
    return templates.TemplateResponse("admin.html", {"request": request, "user": user})


@app.get("/portal", response_class=HTMLResponse)
def portal_workspace(request: Request, user: User | None = Depends(get_optional_user)):
    return templates.TemplateResponse("portal.html", {"request": request, "user": user})


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/auth/login")
def login(payload: dict, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.get("email", "").lower()
    password = payload.get("password", "")
    user = db.scalar(select(User).where(User.email == email).options(joinedload(User.teams)))
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = new_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=session_expiry(),
            user_agent=request.headers.get("user-agent"),
            ip_address=request.client.host if request.client else None,
        )
    )
    db.commit()
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
    return {"user": {"id": user.id, "email": user.email, "role": user.role.value, "full_name": user.full_name}}


@app.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
        if session:
            db.delete(session)
            db.commit()
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@app.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "email": user.email, "role": user.role.value, "full_name": user.full_name, "customer_id": user.customer_id}


@app.get("/tickets")
def list_tickets(
    view: str | None = None,
    status_value: str | None = None,
    priority: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_staff_user),
):
    stmt = build_ticket_filters(staff_ticket_query(user), view=view, status_value=status_value, priority=priority, search=search, user=user)
    tickets = db.scalars(stmt.limit(100)).unique().all()
    return {"items": [serialize_ticket(ticket, include_messages=False) for ticket in tickets]}


@app.get("/tickets/{ticket_id}")
def ticket_detail(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ticket = get_ticket(db, ticket_id)
    require_ticket_access(ticket, user)
    return serialize_ticket(ticket, include_messages=True, staff_view=user.role in STAFF_ROLES)


@app.post("/tickets")
def ticket_create(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    requester = db.get(Customer, payload.get("requester_id"))
    if not requester:
        raise HTTPException(status_code=404, detail="Requester not found")
    channel = db.get(Channel, payload.get("channel_id")) if payload.get("channel_id") else db.scalar(select(Channel).where(Channel.type == ChannelType.WEB))
    ticket = create_ticket(
        db,
        requester=requester,
        subject=payload["subject"],
        body=payload["body"],
        channel=channel,
        actor_user=user,
        team_id=payload.get("team_id"),
        priority=TicketPriority(payload.get("priority", TicketPriority.NORMAL.value)),
        tags=payload.get("tags") or [],
        metadata={"source": "staff_create"},
        request_id=request.state.request_id,
    )
    db.commit()
    return serialize_ticket(get_ticket(db, ticket.id))


@app.patch("/tickets/{ticket_id}")
def ticket_update(ticket_id: int, payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    ticket = get_ticket(db, ticket_id)
    require_ticket_access(ticket, user)
    updated = apply_ticket_updates(db, ticket, payload, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return serialize_ticket(get_ticket(db, updated.id))


@app.post("/tickets/{ticket_id}/assign")
def ticket_assign(ticket_id: int, payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    ticket = get_ticket(db, ticket_id)
    require_ticket_access(ticket, user)
    updated = apply_ticket_updates(db, ticket, {"team_id": payload.get("team_id"), "assignee_id": payload.get("assignee_id")}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return serialize_ticket(get_ticket(db, updated.id))


@app.post("/tickets/{ticket_id}/reply")
async def ticket_reply(
    ticket_id: int,
    request: Request,
    body: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user: User = Depends(get_staff_user),
):
    if not can_reply_externally(user):
        raise HTTPException(status_code=403, detail="External replies are not allowed for this role")
    ticket = get_ticket(db, ticket_id)
    require_ticket_access(ticket, user)
    await add_message(db, ticket, body=body, kind=MessageKind.PUBLIC, actor_user=user, files=files, request_id=request.state.request_id)
    db.commit()
    return serialize_ticket(get_ticket(db, ticket.id))


@app.post("/tickets/{ticket_id}/note")
async def ticket_note(
    ticket_id: int,
    request: Request,
    body: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user: User = Depends(get_staff_user),
):
    ticket = get_ticket(db, ticket_id)
    require_ticket_access(ticket, user)
    await add_message(db, ticket, body=body, kind=MessageKind.INTERNAL, actor_user=user, files=files, request_id=request.state.request_id)
    db.commit()
    return serialize_ticket(get_ticket(db, ticket.id))


@app.post("/tickets/{ticket_id}/follow")
def ticket_follow(ticket_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    ticket = get_ticket(db, ticket_id)
    require_ticket_access(ticket, user)
    existing = db.scalar(select(TicketFollower).where(TicketFollower.ticket_id == ticket.id, TicketFollower.user_id == user.id))
    if not existing:
        db.add(TicketFollower(ticket_id=ticket.id, user_id=user.id))
        audit(db, entity_type="ticket", entity_id=str(ticket.id), action="followed", details={}, actor_user=user, request_id=request.state.request_id)
        db.commit()
    return {"ok": True}


@app.post("/tickets/{ticket_id}/unfollow")
def ticket_unfollow(ticket_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    follower = db.scalar(select(TicketFollower).where(TicketFollower.ticket_id == ticket_id, TicketFollower.user_id == user.id))
    if follower:
        db.delete(follower)
        audit(db, entity_type="ticket", entity_id=str(ticket_id), action="unfollowed", details={}, actor_user=user, request_id=request.state.request_id)
        db.commit()
    return {"ok": True}


@app.post("/tickets/{ticket_id}/merge")
def ticket_merge(ticket_id: int, payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    target = get_ticket(db, ticket_id)
    source = get_ticket(db, payload["source_ticket_id"])
    require_ticket_access(target, user)
    require_ticket_access(source, user)
    merge_tickets(db, target, source, user, request.state.request_id)
    db.commit()
    return serialize_ticket(get_ticket(db, target.id))


@app.post("/tickets/{ticket_id}/split")
def ticket_split_route(ticket_id: int, payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    source = get_ticket(db, ticket_id)
    require_ticket_access(source, user)
    new_ticket = split_ticket(db, source, payload.get("message_ids") or [], user, request.state.request_id)
    db.commit()
    return serialize_ticket(get_ticket(db, new_ticket.id))


@app.get("/customers")
def customer_list(search: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    stmt = select(Customer).order_by(Customer.name.asc())
    if search:
        term = f"%{search.lower()}%"
        stmt = stmt.where(or_(func.lower(Customer.name).like(term), func.lower(Customer.email).like(term)))
    customers = db.scalars(stmt.limit(100)).all()
    return {
        "items": [
            {
                "id": customer.id,
                "name": customer.name,
                "email": customer.email,
                "phone": customer.phone,
                "company": customer.company,
            }
            for customer in customers
        ]
    }


@app.post("/customers")
def customer_create(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    customer = get_or_create_customer(db, payload["name"], payload["email"], payload.get("phone"), payload.get("company"))
    audit(db, entity_type="customer", entity_id=str(customer.id), action="customer_upserted", details={}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return {"id": customer.id, "name": customer.name, "email": customer.email}


@app.post("/customers/{customer_id}/merge")
def customer_merge(customer_id: int, payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    target = db.get(Customer, customer_id)
    source = db.get(Customer, payload["source_customer_id"])
    if not target or not source:
        raise HTTPException(status_code=404, detail="Customer not found")
    merge_customers(db, target, source, user, request.state.request_id)
    db.commit()
    return {"id": target.id, "email": target.email}


@app.get("/teams")
def team_list(db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    teams = db.scalars(select(Team).options(joinedload(Team.members).joinedload(TeamMember.user)).order_by(Team.name.asc())).unique().all()
    return {
        "items": [
            {
                "id": team.id,
                "name": team.name,
                "description": team.description,
                "members": [{"id": member.user.id, "name": member.user.full_name} for member in team.members],
            }
            for team in teams
        ]
    }


@app.post("/teams")
def team_create(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_admin_user)):
    business_hours = db.get(BusinessHours, payload.get("business_hours_id")) if payload.get("business_hours_id") else default_business_hours(db)
    team = Team(name=payload["name"], description=payload.get("description"), business_hours_id=business_hours.id if business_hours else None)
    db.add(team)
    db.flush()
    for user_id in payload.get("member_ids") or []:
        db.add(TeamMember(team_id=team.id, user_id=user_id))
    audit(db, entity_type="team", entity_id=str(team.id), action="team_created", details={}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return {"id": team.id, "name": team.name}


@app.get("/channels")
def channel_list(db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    channels = db.scalars(select(Channel).order_by(Channel.name.asc())).all()
    return {"items": [{"id": channel.id, "name": channel.name, "type": channel.type.value, "address": channel.address} for channel in channels]}


@app.post("/channels")
def channel_create(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_admin_user)):
    channel = Channel(
        name=payload["name"],
        type=ChannelType(payload["type"]),
        address=payload.get("address"),
        signature=payload.get("signature"),
        routing_team_id=payload.get("routing_team_id"),
        config_json=payload.get("config") or {},
    )
    db.add(channel)
    db.flush()
    audit(db, entity_type="channel", entity_id=str(channel.id), action="channel_created", details={}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return {"id": channel.id, "name": channel.name}


@app.get("/slas")
def sla_list(db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    slas = db.scalars(select(SLA).options(joinedload(SLA.business_hours)).order_by(SLA.name.asc())).all()
    return {
        "items": [
            {
                "id": sla.id,
                "name": sla.name,
                "first_response_minutes": sla.first_response_minutes,
                "next_response_minutes": sla.next_response_minutes,
                "resolution_minutes": sla.resolution_minutes,
                "pause_on_pending": sla.pause_on_pending,
                "pause_on_hold": sla.pause_on_hold,
                "business_hours": sla.business_hours.name if sla.business_hours else None,
            }
            for sla in slas
        ]
    }


@app.post("/slas")
def sla_create(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_admin_user)):
    business_hours = db.get(BusinessHours, payload.get("business_hours_id")) if payload.get("business_hours_id") else default_business_hours(db)
    sla = SLA(
        name=payload["name"],
        first_response_minutes=payload.get("first_response_minutes", 60),
        next_response_minutes=payload.get("next_response_minutes", 240),
        resolution_minutes=payload.get("resolution_minutes", 480),
        business_hours_id=business_hours.id if business_hours else None,
        pause_on_pending=payload.get("pause_on_pending", True),
        pause_on_hold=payload.get("pause_on_hold", True),
        is_default=payload.get("is_default", False),
    )
    db.add(sla)
    db.flush()
    audit(db, entity_type="sla", entity_id=str(sla.id), action="sla_created", details={}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return {"id": sla.id, "name": sla.name}


@app.get("/business-hours")
def business_hours_list(db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    items = db.scalars(select(BusinessHours).order_by(BusinessHours.name.asc())).all()
    return {"items": [{"id": item.id, "name": item.name, "timezone": item.timezone, "schedule": item.schedule_json} for item in items]}


@app.post("/business-hours")
def business_hours_create(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_admin_user)):
    item = BusinessHours(name=payload["name"], timezone=payload.get("timezone", "UTC"), schedule_json=payload.get("schedule") or {})
    db.add(item)
    db.flush()
    audit(db, entity_type="business_hours", entity_id=str(item.id), action="business_hours_created", details={}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return {"id": item.id, "name": item.name}


@app.get("/automations")
def automation_list(db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    rules = db.scalars(select(AutomationRule).order_by(AutomationRule.position.asc(), AutomationRule.id.asc())).all()
    return {
        "items": [
            {
                "id": rule.id,
                "name": rule.name,
                "event": rule.event.value,
                "enabled": rule.enabled,
                "conditions": rule.conditions_json,
                "actions": rule.actions_json,
            }
            for rule in rules
        ]
    }


@app.post("/automations")
def automation_create(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_admin_user)):
    rule = AutomationRule(
        name=payload["name"],
        event=AutomationEvent(payload["event"]),
        enabled=payload.get("enabled", True),
        position=payload.get("position", 0),
        conditions_json=payload.get("conditions") or {},
        actions_json=payload.get("actions") or {},
    )
    db.add(rule)
    db.flush()
    audit(db, entity_type="automation", entity_id=str(rule.id), action="automation_created", details={}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return {"id": rule.id, "name": rule.name}


@app.post("/automations/test")
def automation_test(payload: dict, db: Session = Depends(get_db), user: User = Depends(get_admin_user)):
    ticket = get_ticket(db, payload["ticket_id"])
    require_ticket_access(ticket, user)
    run_automations(db, AutomationEvent(payload["event"]), ticket, actor_user=user, context_text=payload.get("context_text", ""))
    db.commit()
    return serialize_ticket(get_ticket(db, ticket.id))


@app.get("/canned-replies")
def canned_reply_list(db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    items = db.scalars(select(CannedReply).order_by(CannedReply.title.asc())).all()
    return {"items": [{"id": item.id, "title": item.title, "body_template": item.body_template} for item in items]}


@app.post("/canned-replies")
def canned_reply_create(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_admin_user)):
    item = CannedReply(title=payload["title"], body_template=payload["body_template"])
    db.add(item)
    db.flush()
    audit(db, entity_type="canned_reply", entity_id=str(item.id), action="canned_reply_created", details={}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return {"id": item.id, "title": item.title}


@app.get("/reports/summary")
def reports_summary(db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    return report_summary(db)


@app.get("/reports/export")
def reports_export(db: Session = Depends(get_db), user: User = Depends(get_staff_user)):
    content = report_csv(db)
    return StreamingResponse(iter([content]), media_type="text/csv", headers={"content-disposition": "attachment; filename=report.csv"})


@app.get("/portal/tickets")
def portal_ticket_list(db: Session = Depends(get_db), user: User = Depends(get_customer_user)):
    tickets = db.scalars(
        select(Ticket)
        .where(Ticket.requester_id == user.customer_id, Ticket.deleted.is_(False))
        .options(
            joinedload(Ticket.requester),
            joinedload(Ticket.assignee),
            joinedload(Ticket.team),
            joinedload(Ticket.channel),
            joinedload(Ticket.messages).joinedload(TicketMessage.author_user),
            joinedload(Ticket.messages).joinedload(TicketMessage.author_customer),
            joinedload(Ticket.messages).joinedload(TicketMessage.attachments),
            joinedload(Ticket.tag_links).joinedload(TicketTagLink.tag),
        )
        .order_by(Ticket.updated_at.desc())
    ).unique().all()
    return {"items": [serialize_ticket(ticket, include_messages=False, staff_view=False) for ticket in tickets]}


@app.get("/portal/tickets/{ticket_id}")
def portal_ticket_detail(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(get_customer_user)):
    ticket = get_ticket(db, ticket_id)
    if ticket.requester_id != user.customer_id:
        raise HTTPException(status_code=403, detail="Ticket access denied")
    return serialize_ticket(ticket, include_messages=True, staff_view=False)


@app.post("/portal/tickets")
def portal_ticket_create(
    request: Request,
    subject: str = Form(...),
    body: str = Form(...),
    name: str = Form(...),
    email: str = Form(...),
    phone: str | None = Form(default=None),
    company: str | None = Form(default=None),
    db: Session = Depends(get_db),
):
    customer = get_or_create_customer(db, name=name, email=email, phone=phone, company=company)
    channel = db.scalar(select(Channel).where(Channel.type == ChannelType.WEB))
    ticket = create_ticket(
        db,
        requester=customer,
        subject=subject,
        body=body,
        channel=channel,
        actor_customer=customer,
        metadata={"source": "portal"},
        request_id=request.state.request_id,
    )
    db.commit()
    return serialize_ticket(get_ticket(db, ticket.id), staff_view=False)


@app.post("/portal/tickets/{ticket_id}/reply")
async def portal_ticket_reply(
    ticket_id: int,
    request: Request,
    body: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user: User = Depends(get_customer_user),
):
    ticket = get_ticket(db, ticket_id)
    if ticket.requester_id != user.customer_id:
        raise HTTPException(status_code=403, detail="Ticket access denied")
    await add_message(db, ticket, body=body, kind=MessageKind.PUBLIC, actor_customer=user.customer, files=files, request_id=request.state.request_id)
    db.commit()
    return serialize_ticket(get_ticket(db, ticket.id), staff_view=False)


@app.post("/integrations/inbound/email")
def inbound_email(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, Role.INTEGRATION_BOT, Role.INSTANCE_ADMIN, Role.SUPPORT_MANAGER)
    external_id = payload.get("message_id")
    if not external_id:
        raise HTTPException(status_code=400, detail="message_id is required")
    existing = db.scalar(select(InboundMessage).where(InboundMessage.source == "email", InboundMessage.external_id == external_id))
    if existing:
        ticket = get_ticket(db, existing.ticket_id)
        return {"duplicate": True, "ticket_id": ticket.id, "ticket_number": ticket.number}
    customer = get_or_create_customer(db, payload.get("from_name") or payload["from_email"], payload["from_email"])
    channel = db.scalar(select(Channel).where(Channel.type == ChannelType.EMAIL))
    ticket = create_ticket(
        db,
        requester=customer,
        subject=payload.get("subject") or f"Email from {customer.email}",
        body=payload.get("body") or "",
        channel=channel,
        actor_customer=customer,
        metadata={"headers": payload.get("headers") or {}, "message_id": external_id},
        request_id=request.state.request_id,
    )
    db.add(InboundMessage(source="email", external_id=external_id, ticket_id=ticket.id, channel_id=channel.id if channel else None))
    db.commit()
    return {"duplicate": False, "ticket_id": ticket.id, "ticket_number": ticket.number}


@app.post("/integrations/inbound/webhook")
def inbound_webhook(payload: dict, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, Role.INTEGRATION_BOT, Role.INSTANCE_ADMIN, Role.SUPPORT_MANAGER)
    external_id = payload.get("external_id")
    if not external_id:
        raise HTTPException(status_code=400, detail="external_id is required")
    existing = db.scalar(select(InboundMessage).where(InboundMessage.source == "webhook", InboundMessage.external_id == external_id))
    if existing:
        ticket = get_ticket(db, existing.ticket_id)
        return {"duplicate": True, "ticket_id": ticket.id}
    customer = get_or_create_customer(db, payload.get("name") or payload["email"], payload["email"])
    channel = db.scalar(select(Channel).where(Channel.type == ChannelType.API))
    ticket = create_ticket(
        db,
        requester=customer,
        subject=payload.get("subject") or "Webhook ticket",
        body=payload.get("body") or "",
        channel=channel,
        actor_customer=customer,
        metadata={"external_id": external_id},
        request_id=request.state.request_id,
    )
    db.add(InboundMessage(source="webhook", external_id=external_id, ticket_id=ticket.id, channel_id=channel.id if channel else None))
    db.commit()
    return {"duplicate": False, "ticket_id": ticket.id}


@app.get("/data/bootstrap")
def bootstrap_data(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.role in STAFF_ROLES:
        teams = db.scalars(select(Team).order_by(Team.name.asc())).all()
        users = db.scalars(
            select(User)
            .where(User.role.in_([Role.INSTANCE_ADMIN, Role.SUPPORT_MANAGER, Role.AGENT, Role.LIGHT_AGENT]))
            .order_by(User.full_name.asc())
        ).all()
        canned = db.scalars(select(CannedReply).order_by(CannedReply.title.asc())).all()
        return {
            "teams": [{"id": team.id, "name": team.name} for team in teams],
            "users": [{"id": item.id, "name": item.full_name, "role": item.role.value} for item in users],
            "canned_replies": [{"id": item.id, "title": item.title, "body_template": item.body_template} for item in canned],
            "me": {"id": user.id, "full_name": user.full_name, "role": user.role.value},
        }
    return {"me": {"id": user.id, "full_name": user.full_name, "role": user.role.value}}
